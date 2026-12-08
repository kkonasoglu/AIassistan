"""Sorun listesi: giriş yapan HERKES bilgi bankasındaki kayıtlara sormadan göz atabilir (salt okunur).

Ekleme/düzenleme/silme yine yalnızca admin (admin.py). Silinmiş kayıtlar ve yazar bilgisi dönmez.
"""
from fastapi import APIRouter, Depends

from app.api.deps import current_user
from app.services import knowledge
from app.services.intent import norm
from app.services.users import User

router = APIRouter()


@router.get("/problems")
def problems(user: User = Depends(current_user)):
    records = knowledge.list_all()
    return [{"id": r["id"], "title": r["title"], "solution": r["solution"]}
            for r in sorted(records, key=lambda r: norm(r["title"]))]
