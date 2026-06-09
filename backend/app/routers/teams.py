from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session, joinedload
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime
from app.database import get_db
from app.models.user import User
from app.models.team import Team, TeamMember, TeamRole
from app.dependencies import get_current_user, require_admin

router = APIRouter(prefix="/api/teams", tags=["团队管理"])


class TeamCreate(BaseModel):
    name: str
    description: Optional[str] = None


class TeamUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class TeamMemberAdd(BaseModel):
    user_id: int
    role: str = "member"


class TeamMemberResponse(BaseModel):
    id: int
    user_id: int
    username: Optional[str] = None
    email: Optional[str] = None
    role: str
    joined_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class TeamResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    created_by: int
    member_count: int = 0
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


@router.get("")
def list_teams(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Team)
    if current_user.role.value != "admin":
        user_team_ids = [
            m.team_id for m in db.query(TeamMember.team_id).filter(
                TeamMember.user_id == current_user.id
            ).all()
        ]
        query = query.filter(
            (Team.created_by == current_user.id) | (Team.id.in_(user_team_ids))
        )

    total = query.count()
    teams = query.offset(skip).limit(limit).all()

    result = []
    for team in teams:
        member_count = db.query(TeamMember).filter(TeamMember.team_id == team.id).count()
        result.append({
            "id": team.id,
            "name": team.name,
            "description": team.description,
            "created_by": team.created_by,
            "member_count": member_count,
            "created_at": team.created_at,
        })

    return {"total": total, "teams": result}


@router.post("")
def create_team(
    team_data: TeamCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    existing = db.query(Team).filter(Team.name == team_data.name).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Team name already exists"
        )

    team = Team(
        name=team_data.name,
        description=team_data.description,
        created_by=current_user.id
    )
    db.add(team)
    db.flush()

    owner_member = TeamMember(
        team_id=team.id,
        user_id=current_user.id,
        role=TeamRole.OWNER
    )
    db.add(owner_member)
    db.commit()
    db.refresh(team)

    return {
        "id": team.id,
        "name": team.name,
        "description": team.description,
        "created_by": team.created_by,
        "created_at": team.created_at,
    }


@router.get("/{team_id}")
def get_team(
    team_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    team = db.query(Team).filter(Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    if current_user.role.value != "admin":
        is_member = db.query(TeamMember).filter(
            TeamMember.team_id == team_id,
            TeamMember.user_id == current_user.id
        ).first()
        if not is_member and team.created_by != current_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    member_count = db.query(TeamMember).filter(TeamMember.team_id == team_id).count()
    return {
        "id": team.id,
        "name": team.name,
        "description": team.description,
        "created_by": team.created_by,
        "member_count": member_count,
        "created_at": team.created_at,
    }


@router.put("/{team_id}")
def update_team(
    team_id: int,
    team_data: TeamUpdate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    team = db.query(Team).filter(Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    if team_data.name is not None:
        dup = db.query(Team).filter(Team.name == team_data.name, Team.id != team_id).first()
        if dup:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Team name already exists")
        team.name = team_data.name
    if team_data.description is not None:
        team.description = team_data.description

    db.commit()
    db.refresh(team)
    return {
        "id": team.id,
        "name": team.name,
        "description": team.description,
        "created_by": team.created_by,
        "created_at": team.created_at,
    }


@router.delete("/{team_id}")
def delete_team(
    team_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    team = db.query(Team).filter(Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    db.query(TeamMember).filter(TeamMember.team_id == team_id).delete()
    db.delete(team)
    db.commit()
    return {"message": "Team deleted successfully"}


@router.get("/{team_id}/members")
def list_team_members(
    team_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    team = db.query(Team).filter(Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    members = db.query(TeamMember).options(
        joinedload(TeamMember.user)
    ).filter(TeamMember.team_id == team_id).all()

    return [
        {
            "id": m.id,
            "user_id": m.user_id,
            "username": m.user.username if m.user else None,
            "email": m.user.email if m.user else None,
            "role": m.role.value,
            "joined_at": m.joined_at,
        }
        for m in members
    ]


@router.post("/{team_id}/members")
def add_team_member(
    team_id: int,
    member_data: TeamMemberAdd,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    team = db.query(Team).filter(Team.id == team_id).first()
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    user = db.query(User).filter(User.id == member_data.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    existing = db.query(TeamMember).filter(
        TeamMember.team_id == team_id,
        TeamMember.user_id == member_data.user_id
    ).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User is already a team member")

    try:
        role = TeamRole(member_data.role)
    except ValueError:
        role = TeamRole.MEMBER

    member = TeamMember(
        team_id=team_id,
        user_id=member_data.user_id,
        role=role
    )
    db.add(member)
    db.commit()
    db.refresh(member)

    return {
        "id": member.id,
        "user_id": member.user_id,
        "username": user.username,
        "role": member.role.value,
        "joined_at": member.joined_at,
    }


@router.delete("/{team_id}/members/{user_id}")
def remove_team_member(
    team_id: int,
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    member = db.query(TeamMember).filter(
        TeamMember.team_id == team_id,
        TeamMember.user_id == user_id
    ).first()
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    if member.role == TeamRole.OWNER:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove team owner")

    db.delete(member)
    db.commit()
    return {"message": "Member removed successfully"}
