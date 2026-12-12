from sqlalchemy import (ForeignKey, UniqueConstraint, String, Text, Integer,
                        Float, Boolean, JSON, LargeBinary)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Batch(Base):
    __tablename__ = 'batches'
    __table_args__ = (UniqueConstraint('batch_key', 'file_hash'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_key: Mapped[str] = mapped_column(String(200))
    file_hash: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(30), default='registered')
    error: Mapped[str | None] = mapped_column(Text)


class Dialog(Base):
    __tablename__ = 'dialogs'
    __table_args__ = (UniqueConstraint('batch_key', 'sample_id', 'content_hash'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_key: Mapped[str] = mapped_column(String(200))
    sample_id: Mapped[str] = mapped_column(String(200))
    content_hash: Mapped[str] = mapped_column(String(64))
    business_id: Mapped[str] = mapped_column(String(200))
    segment: Mapped[str | None] = mapped_column(String(200))
    types: Mapped[list] = mapped_column(JSON, default=list)
    noise: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(30), default='pending')


class BatchDialog(Base):
    __tablename__ = 'batch_dialogs'
    batch_id: Mapped[int] = mapped_column(ForeignKey('batches.id'), primary_key=True)
    dialog_id: Mapped[int] = mapped_column(ForeignKey('dialogs.id'), primary_key=True)


class Message(Base):
    __tablename__ = 'messages'
    __table_args__ = (UniqueConstraint('dialog_id', 'position'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    dialog_id: Mapped[int] = mapped_column(ForeignKey('dialogs.id'))
    position: Mapped[int] = mapped_column(Integer)
    author: Mapped[str] = mapped_column(String(30))
    text: Mapped[str] = mapped_column(Text)


class Evidence(Base):
    __tablename__ = 'evidence'
    __table_args__ = (UniqueConstraint('message_id', 'start', 'end'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey('messages.id'))
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    quote: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(30))
    csm_experience: Mapped[str | None] = mapped_column(String(30))
    quality: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(20))
    taxonomy_tags: Mapped[list] = mapped_column(JSON)
    taxonomy_version: Mapped[str] = mapped_column(String(40))


class Job(Base):
    __tablename__ = 'jobs'
    id: Mapped[int] = mapped_column(primary_key=True)
    dialog_id: Mapped[int] = mapped_column(ForeignKey('dialogs.id'))
    situation: Mapped[str] = mapped_column(Text)
    desired_progress: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)


class JobEvidence(Base):
    __tablename__ = 'job_evidence'
    job_id: Mapped[int] = mapped_column(ForeignKey('jobs.id'), primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey('evidence.id'), primary_key=True)


class ProposedSolution(Base):
    __tablename__ = 'proposed_solutions'
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey('jobs.id'))
    text: Mapped[str] = mapped_column(Text)


class ReviewItem(Base):
    __tablename__ = 'review_items'
    id: Mapped[int] = mapped_column(primary_key=True)
    dialog_id: Mapped[int] = mapped_column(ForeignKey('dialogs.id'))
    reason: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSON)
