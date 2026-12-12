import json
import os
import httpx
from celery import Celery, chain
from kombu.exceptions import OperationalError
from .db import make_sessions
from .domain import EvidenceValidator
from .llm import HttpLLMAdapter, EvidenceExtractor, JobExtractor
from .services import ImportService, Pass1Orchestrator
from .repositories import BatchRepository


celery_app = Celery('mindbox', broker=os.environ.get('REDIS_URL', 'redis://localhost:6379/0'))
celery_app.conf.update(task_ignore_result=True, task_acks_late=True,
                       task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
                       worker_concurrency=1, broker_connection_retry_on_startup=True)


def sessions_from_env():
    return make_sessions(os.environ['DATABASE_URL'])


def mark_failed(sessions, batch_id, exc):
    with sessions.begin() as session:
        BatchRepository(session).set_status(batch_id, 'failed', type(exc).__name__)


@celery_app.task(bind=True, max_retries=3, name='import_batch')
def import_batch(self, batch_id: int):
    sessions = sessions_from_env()
    try:
        ImportService(sessions).import_batch(batch_id)
    except ValueError as exc:
        mark_failed(sessions, batch_id, exc)
        raise  # Некорректный файл — повтор без исправления бессмысленен.
    except Exception as exc:
        mark_failed(sessions, batch_id, exc)
        raise self.retry(exc=RuntimeError(type(exc).__name__), countdown=30) from None


@celery_app.task(bind=True, max_retries=3, name='extract_jobs')
def extract_jobs(self, batch_id: int):
    sessions = sessions_from_env()
    try:
        # Версионированный словарь предоставляется заказчиком; пример — только для теста.
        tags = json.loads(os.environ['TAXONOMY_TAGS'])
        with httpx.Client(timeout=60) as client:
            llm = HttpLLMAdapter(client, os.environ['LLM_URL'], os.environ['LLM_MODEL'], os.environ['LLM_API_KEY'])
            Pass1Orchestrator(sessions, EvidenceExtractor(llm, tags), EvidenceValidator(frozenset(tags)),
                              JobExtractor(llm), os.environ['TAXONOMY_VERSION'],
                              float(os.environ.get('JOB_THRESHOLD', '0.8'))).run(batch_id)
    except Exception as exc:
        mark_failed(sessions, batch_id, exc)
        raise self.retry(exc=RuntimeError(type(exc).__name__), countdown=30) from None


def publish(batch_id: int) -> None:
    try:
        chain(import_batch.si(batch_id), extract_jobs.si(batch_id)).apply_async()
    except OperationalError as exc:
        raise ConnectionError('Celery broker unavailable') from exc
