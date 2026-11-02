from __future__ import annotations

from sqlmodel import Session, select

from backend.app.models import ApplySession


class ApplySessionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, session_id: str) -> ApplySession | None:
        return self.session.get(ApplySession, session_id)

    def get_by_token_hash(self, token_hash: str) -> ApplySession | None:
        return self.session.exec(
            select(ApplySession).where(ApplySession.fill_token_hash == token_hash)
        ).first()

    def add(self, item: ApplySession) -> ApplySession:
        self.session.add(item)
        return item
