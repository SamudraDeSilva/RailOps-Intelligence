"""User-specific locale: no organisation-wide setting, no external translation."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from typing import Literal
from sqlalchemy.orm import Session
from .database import db_session
from .security import current_user

LANGUAGES = {'en':'English','es':'Spanish','fr':'French','de':'German','pt':'Portuguese','ar':'Arabic','hi':'Hindi','zh':'Simplified Chinese','ja':'Japanese','ru':'Russian','si':'Sinhala'}
router = APIRouter(prefix='/api/me', tags=['Personal preferences'])

class LanguagePreference(BaseModel):
    model_config = ConfigDict(extra='forbid')
    language: Literal['en','es','fr','de','pt','ar','hi','zh','ja','ru','si']

def language_for(user):
    value = getattr(user, 'language', 'en')
    return value if value in LANGUAGES else 'en'

@router.get('/language')
def get_language(user=Depends(current_user)):
    return {'language':language_for(user)}

@router.put('/language')
def set_language(body:LanguagePreference,user=Depends(current_user),db:Session=Depends(db_session)):
    user.language=body.language
    db.add(user)
    db.commit()
    return {'language':language_for(user)}
