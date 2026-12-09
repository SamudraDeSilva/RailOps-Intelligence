"""Create the first web administrator for a new local RailOps workspace. Password via stdin."""
import json,sys
from sqlalchemy import select
from .database import init_db, SessionLocal, engine
from .models import User
from .security import create_user

def main():
    if engine.dialect.name!='sqlite':raise RuntimeError('Initial local setup only. Configure a dedicated cloud database after setup.')
    args=json.load(sys.stdin);init_db()
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is not None:raise RuntimeError('Web accounts already exist; setup will not overwrite them.')
        u,code=create_user(db,args['username'],args['password'],'admin');db.commit()
        print(json.dumps({'username':u.username,'recovery_code':code}))
if __name__=='__main__':main()
