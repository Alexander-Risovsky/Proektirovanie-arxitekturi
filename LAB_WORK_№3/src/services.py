from hashlib import sha256
from io import BytesIO
from typing import Callable
from sqlalchemy.exc import IntegrityError
from .domain import DialogInput, content_hash, EvidenceValidator, job_review_reason
from .llm import EvidenceExtractor, JobExtractor
from .repositories import (BatchRepository, DialogRepository, EvidenceRepository,
                           JobRepository, ReviewRepository)


def batch_state(batch):
    return {'batch_id': batch.id, 'batch_key': batch.batch_key,
            'status': batch.status, 'error': batch.error}


class BatchService:
    def __init__(self, sessions, publish: Callable[[int], None]):
        self.sessions, self.publish = sessions, publish

    def register(self, batch_key: str, content: bytes) -> dict:
        digest = sha256(content).hexdigest()
        try:
            with self.sessions.begin() as session:
                repo = BatchRepository(session)
                batch = repo.find(batch_key, digest)
                if batch is None:
                    batch = repo.add(batch_key, digest, content)
                state = batch_state(batch)
        except IntegrityError:  # Одновременная регистрация того же файла.
            with self.sessions() as session:
                batch = BatchRepository(session).find(batch_key, digest)
                if batch is None:
                    raise
                state = batch_state(batch)
        # В БД файл уже зафиксирован; при ошибке брокера можно повторить POST.
        if state['status'] in {'registered', 'failed'}:
            self.publish(state['batch_id'])
        return state

    def status(self, batch_id: int) -> dict:
        with self.sessions() as session:
            batch = BatchRepository(session).get(batch_id)
            if batch is None:
                raise LookupError('batch not found')
            return batch_state(batch)

    def retry(self, batch_id: int) -> dict:
        state = self.status(batch_id)
        if state['status'] in {'registered', 'failed', 'needs_review'}:
            self.publish(batch_id)
        return state


class ImportService:
    def __init__(self, sessions):
        self.sessions = sessions

    def import_batch(self, batch_id: int) -> None:
        with self.sessions.begin() as session:
            batches = BatchRepository(session)
            batch = batches.get(batch_id)
            if batch.status in {'imported', 'analysing', 'completed', 'needs_review'}:
                return
            batches.set_status(batch_id, 'importing')
        with self.sessions.begin() as session:
            batches, dialogs = BatchRepository(session), DialogRepository(session)
            batch = batches.get(batch_id)
            seen = {}
            for line_number, line in enumerate(BytesIO(batch.content), 1):
                if not line.strip():
                    continue
                try:
                    data = DialogInput.model_validate_json(line)
                except ValueError as exc:
                    raise ValueError(f'invalid JSONL at line {line_number}') from None
                digest = content_hash(data)
                if data.sample_id in seen and seen[data.sample_id] != digest:
                    raise ValueError(f'conflicting sample_id at line {line_number}')
                seen[data.sample_id] = digest
                dialog_id = dialogs.upsert(batch.batch_key, data, digest)
                dialogs.attach(batch_id, dialog_id)
            if not seen:
                raise ValueError('empty JSONL batch')
            batches.set_status(batch_id, 'imported')


class Pass1Orchestrator:
    def __init__(self, sessions, evidence_extractor: EvidenceExtractor,
                 validator: EvidenceValidator, job_extractor: JobExtractor,
                 taxonomy_version: str, job_threshold: float):
        self.sessions = sessions
        self.evidence_extractor, self.validator = evidence_extractor, validator
        self.job_extractor = job_extractor
        self.taxonomy_version, self.job_threshold = taxonomy_version, job_threshold

    def run(self, batch_id: int) -> None:
        with self.sessions.begin() as session:
            batches = BatchRepository(session)
            if batches.get(batch_id).status == 'completed':
                return
            batches.set_status(batch_id, 'analysing')
            ids = [d.id for d in DialogRepository(session).for_batch(batch_id)
                   if d.status != 'processed']
        for dialog_id in ids:
            self.process_dialog(dialog_id)
        with self.sessions.begin() as session:
            status = 'needs_review' if ReviewRepository(session).has_for_batch(batch_id) else 'completed'
            BatchRepository(session).set_status(batch_id, status)

    def process_dialog(self, dialog_id: int) -> None:
        with self.sessions() as session:
            dialogs = DialogRepository(session)
            if dialogs.get(dialog_id).status == 'processed':
                return
            messages = dialogs.messages(dialog_id)
        # LLM-вызовы выполняются вне транзакции записи.
        extraction = self.evidence_extractor.extract(messages)
        valid, issues, spans = [], [], set()
        for candidate in extraction.evidence:
            reason = self.validator.validate(candidate, messages)
            if reason:
                issues.append((reason, candidate.model_dump()))
                continue
            span = (candidate.message_ref, candidate.start, candidate.end)
            if span not in spans:
                valid.append(candidate)
                spans.add(span)

        if issues:
            # Консервативная политика: до повторной проверки не публикуем
            # ни Job, ни набор Evidence этого диалога. Другие диалоги не затронуты.
            with self.sessions.begin() as session:
                ReviewRepository(session).replace(dialog_id, issues)
                DialogRepository(session).save_analysis(dialog_id, extraction.types, extraction.noise, 'invalid_evidence')
            return

        candidates = self.job_extractor.extract(valid).jobs if valid else []
        accepted = []
        for candidate in candidates:
            reason = job_review_reason(candidate, len(valid), self.job_threshold)
            if reason:
                issues.append((reason, candidate.model_dump()))
            else:
                accepted.append(candidate)
        if valid and not candidates:
            issues.append(('no_job', {}))

        # Атомарный checkpoint: либо весь результат диалога, либо ничего.
        with self.sessions.begin() as session:
            dialogs = DialogRepository(session)
            if dialogs.get(dialog_id).status == 'processed':
                return
            evidence, jobs = EvidenceRepository(session), JobRepository(session)
            evidence_ids = [evidence.add(messages[e.message_ref]['id'], e, self.taxonomy_version) for e in valid]
            for candidate in accepted:
                jobs.add(dialog_id, candidate, [evidence_ids[ref] for ref in candidate.evidence_refs])
            ReviewRepository(session).replace(dialog_id, issues)
            dialogs.save_analysis(dialog_id, extraction.types, extraction.noise, 'processed')
