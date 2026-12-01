"""Announcements: Admin/HR post, everyone reads (shown on the dashboards)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import User, Post
from .auth import current_user, roles

router = APIRouter(prefix="/api/posts", tags=["Posts"])
class PostIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=5000)

@router.get("")
def list_posts(_: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Post, User.email).outerjoin(User, User.id == Post.author_user_id).order_by(Post.created_at.desc()).limit(30)).all()
    return [{"id": p.id, "title": p.title, "body": p.body, "author": email, "created_at": p.created_at} for p, email in rows]

@router.post("")
def create_post(b: PostIn, user: User = Depends(roles("admin", "hr")), db: Session = Depends(get_db)):
    p = Post(title=b.title.strip(), body=b.body, author_user_id=user.id); db.add(p); db.commit(); return {"id": p.id}

@router.delete("/{post_id}")
def delete_post(post_id: int, _: User = Depends(roles("admin", "hr")), db: Session = Depends(get_db)):
    p = db.get(Post, post_id)
    if not p: raise HTTPException(404, "Post not found")
    db.delete(p); db.commit(); return {"message": "Post deleted"}
