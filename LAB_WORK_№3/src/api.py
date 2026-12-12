from secrets import compare_digest
from typing import Annotated
from fastapi import FastAPI, APIRouter, Body, Depends, Header, HTTPException, Query
from .services import BatchService


def create_app(sessions, publish, po_token: str) -> FastAPI:
    if not po_token:
        raise ValueError('PO_TOKEN is required')
    app = FastAPI(title='Mindbox: import and Pass 1')
    router = APIRouter(prefix='/batches')
    service = BatchService(sessions, publish)

    def require_po(authorization: Annotated[str | None, Header()] = None):
        expected = f'Bearer {po_token}'
        if authorization is None or not compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(401, 'Unauthorized')

    @router.post('', status_code=202, dependencies=[Depends(require_po)])
    def upload_batch(batch_key: Annotated[str, Query(min_length=1, max_length=200)],
                     content: Annotated[bytes, Body(media_type='application/x-ndjson')]):
        if not batch_key.strip() or not content.strip():
            raise HTTPException(422, 'batch_key and JSONL content required')
        try:
            return service.register(batch_key.strip(), content)
        except ConnectionError:
            raise HTTPException(503, 'Broker unavailable; retry the same upload')

    @router.get('/{batch_id}', dependencies=[Depends(require_po)])
    def get_status(batch_id: int):
        try:
            return service.status(batch_id)
        except LookupError:
            raise HTTPException(404, 'Batch not found')

    @router.post('/{batch_id}/retry', status_code=202, dependencies=[Depends(require_po)])
    def retry_batch(batch_id: int):
        try:
            return service.retry(batch_id)
        except LookupError:
            raise HTTPException(404, 'Batch not found')
        except ConnectionError:
            raise HTTPException(503, 'Broker unavailable')

    app.include_router(router)
    return app
