from sqlalchemy import select, delete
from sqlalchemy.orm import Session
from .models import (Batch, Dialog, BatchDialog, Message, Evidence, Job,
                     JobEvidence, ProposedSolution, ReviewItem)


class BatchRepository:
    def __init__(self, session: Session):
        self.session = session

    def find(self, key: str):
        return self.session.scalar(
            select(Batch).where(Batch.batch_key == key)
        )

    def get(self, batch_id: int):
        return self.session.get(Batch, batch_id)

    def add(self, key: str, file_hash: str, content: bytes):
        batch = Batch(batch_key=key, file_hash=file_hash, content=content)
        self.session.add(batch)
        self.session.flush()
        return batch

    def set_status(self, batch_id: int, status: str, error: str | None = None):
        batch = self.get(batch_id)
        batch.status, batch.error = status, error


class DialogRepository:

    def __init__(self, session: Session):
        self.session = session

    def get(self, dialog_id: int):
        return self.session.get(Dialog, dialog_id)

    def upsert(self, batch_id, data, digest):
        dialog = self.session.scalar(select(Dialog).where(
            Dialog.batch_id == batch_id, Dialog.sample_id == data.sample_id,
            Dialog.content_hash == digest))
        if dialog is None:
            dialog = Dialog(batch_id=batch_id, sample_id=data.sample_id,
                            content_hash=digest, business_id=data.business_id, segment=data.segment)
            self.session.add(dialog)
            self.session.flush()
            self.session.add_all([Message(dialog_id=dialog.id, position=i, author=m.author, text=m.text)
                                  for i, m in enumerate(data.messages)])
        return dialog.id

    def attach(self, batch_id: int, dialog_id: int):
        if self.session.get(BatchDialog, (batch_id, dialog_id)) is None:
            self.session.add(BatchDialog(batch_id=batch_id, dialog_id=dialog_id))

    def for_batch(self, batch_id: int):
        return list(
            self.session.scalars(
                select(Dialog)
                .where(Dialog.batch_id == batch_id)
                .order_by(Dialog.id)
            )
        )

    def messages(self, dialog_id: int) -> list[dict]:
        rows = self.session.scalars(select(Message).where(Message.dialog_id == dialog_id).order_by(Message.position))
        return [{'id': m.id, 'author': m.author, 'text': m.text} for m in rows]

    def save_analysis(self, dialog_id, types, noise, status):
        dialog = self.get(dialog_id)
        dialog.types, dialog.noise, dialog.status = types, noise, status


class EvidenceRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, message_id, candidate, taxonomy_version):
        fields = candidate.model_dump(exclude={'message_ref'})
        row = Evidence(message_id=message_id, taxonomy_version=taxonomy_version, **fields)
        self.session.add(row)
        self.session.flush()
        return row.id


class JobRepository:

    def __init__(self, session: Session):
        self.session = session

    def add(self, dialog_id, candidate, evidence_ids):
        job = Job(dialog_id=dialog_id, situation=candidate.situation.strip(),
                  desired_progress=candidate.desired_progress.strip(), confidence=candidate.confidence)
        self.session.add(job)
        self.session.flush()
        self.session.add_all([JobEvidence(job_id=job.id, evidence_id=i) for i in dict.fromkeys(evidence_ids)])
        self.session.add_all([ProposedSolution(job_id=job.id, text=s.strip())
                              for s in dict.fromkeys(candidate.proposed_solutions) if s.strip()])
        return job.id


class ReviewRepository:
    def __init__(self, session: Session):
        self.session = session

    def replace(self, dialog_id: int, issues: list[tuple[str, dict]]):
        self.session.execute(delete(ReviewItem).where(ReviewItem.dialog_id == dialog_id))
        self.session.add_all([ReviewItem(dialog_id=dialog_id, reason=reason, payload=payload)
                              for reason, payload in issues])

    def has_for_batch(self, batch_id: int) -> bool:
        return self.session.scalar(
            select(ReviewItem.id)
            .join(Dialog, Dialog.id == ReviewItem.dialog_id)
            .where(Dialog.batch_id == batch_id)
            .limit(1)
        ) is not None
