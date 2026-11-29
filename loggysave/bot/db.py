from datetime import datetime, timedelta, timezone

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, String, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .config import DATABASE_URL

# code -> (название, дней, цена в звёздах)
PLANS = {
    "week": ("Неделя", 7, 15),
    "month": ("Месяц", 30, 35),
    "year": ("Год", 365, 115),
    "forever": ("Навсегда", None, 200),
}


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    first_name: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    premium_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    premium_forever: Mapped[bool] = mapped_column(Boolean, default=False)

    connected: Mapped[bool] = mapped_column(Boolean, default=False)
    connection_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    rights: Mapped[dict] = mapped_column(JSON, default=dict)

    notify_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    notify_edited: Mapped[bool] = mapped_column(Boolean, default=False)

    @property
    def is_premium(self) -> bool:
        return bool(self.premium_forever or (self.premium_until and self.premium_until > now()))

    @property
    def premium_label(self) -> str:
        if self.premium_forever:
            return "Premium активен (навсегда)"
        if self.premium_until and self.premium_until > now():
            return f"Premium активен до {self.premium_until:%d.%m.%Y}"
        return "Premium не активен"


engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def touch_user(s, tg_user) -> User:
    u = await s.get(User, tg_user.id)
    if u is None:
        u = User(id=tg_user.id)
        s.add(u)
    u.username = tg_user.username
    u.first_name = tg_user.first_name or ""
    await s.flush()
    return u


async def find_user(s, query: str) -> User | None:
    query = query.strip().lstrip("@")
    if query.isdigit():
        return await s.get(User, int(query))
    res = await s.execute(select(User).where(func.lower(User.username) == query.lower()))
    return res.scalars().first()


def grant_premium(u: User, plan: str) -> None:
    days = PLANS[plan][1]
    if days is None:
        u.premium_forever = True
        return
    base = u.premium_until if u.premium_until and u.premium_until > now() else now()
    u.premium_until = base + timedelta(days=days)


def revoke_premium(u: User) -> None:
    u.premium_forever = False
    u.premium_until = None
