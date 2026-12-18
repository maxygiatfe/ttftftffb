from datetime import datetime, timedelta, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        TypeDecorator, UniqueConstraint, func, inspect, select, text, update)
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from . import secure
from .config import DATABASE_URL

# code -> (название, дней, цена в звёздах)
PLANS = {
    "week": ("Неделя", 7, 50),
    "month": ("Месяц", 30, 200),
    "year": ("Год", 365, 450),
    "forever": ("Навсегда", None, 1000),
}


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class EncText(TypeDecorator):
    """Text, который шифруется при записи (если задан ENCRYPT_KEY) и расшифровывается при чтении."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return secure.enc(value)

    def process_result_value(self, value, dialect):
        return secure.dec(value)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    first_name: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    premium_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    premium_forever: Mapped[bool] = mapped_column(Boolean, default=False)

    connected: Mapped[bool] = mapped_column(Boolean, default=False)
    connection_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)  # по нему ищем владельца на каждое бизнес-событие
    rights: Mapped[dict] = mapped_column(JSON, default=dict)

    notify_deleted: Mapped[bool] = mapped_column(Boolean, default=True)   # уведомления включены сразу, даже без Premium
    notify_edited: Mapped[bool] = mapped_column(Boolean, default=True)

    autoreply_on: Mapped[bool] = mapped_column(Boolean, default=False)
    autoreply_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    banned: Mapped[bool] = mapped_column(Boolean, default=False)
    digest_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    digest_sent: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    renewal_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    award_title: Mapped[str | None] = mapped_column(String(48), nullable=True)
    gift_token: Mapped[str | None] = mapped_column(String(32), nullable=True)
    expiry_notified: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # о каком сроке уже напомнили
    trial_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source_tag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    trial_used: Mapped[bool] = mapped_column(Boolean, default=False)
    referred_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)  # кто пригласил
    ref_reward_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ref_reward_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ref_rewarded: Mapped[bool] = mapped_column(Boolean, default=False)  # пригласивший уже получил бонус за этого человека
    ai_on: Mapped[bool] = mapped_column(Boolean, default=False)         # ИИ-автоответчик
    ai_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)  # инструкция для ИИ от владельца
    profile_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status_applied_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status_base_first: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status_base_last: Mapped[str | None] = mapped_column(String(64), nullable=True)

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


PK = BigInteger().with_variant(Integer, "sqlite")


class BusinessChat(Base):
    """Диалог владельца бота с собеседником (для списка «Мои чаты»)."""

    __tablename__ = "business_chats"

    owner_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(EncText, default="")
    username: Mapped[str | None] = mapped_column(EncText, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class SavedMessage(Base):
    __tablename__ = "saved_messages"
    __table_args__ = (
        UniqueConstraint("owner_id", "chat_id", "message_id", name="uq_saved_msg"),
        Index("ix_saved_owner_chat_date", "owner_id", "chat_id", "date"),
        Index("ix_saved_owner_chat_id", "owner_id", "chat_id", "id"),  # пагинация по id
        Index("ix_saved_owner_id", "owner_id", "id"),  # поиск по всем чатам владельца
        Index("ix_saved_date", "date"),  # очистка по сроку хранения
    )

    id: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(BigInteger)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int] = mapped_column(BigInteger)
    sender_id: Mapped[int] = mapped_column(BigInteger)
    sender_name: Mapped[str] = mapped_column(EncText, default="")
    is_outgoing: Mapped[bool] = mapped_column(Boolean, default=False)  # отправил сам владелец
    content_type: Mapped[str] = mapped_column(String(32), default="text")
    text: Mapped[str | None] = mapped_column(EncText, nullable=True)
    file_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    date: Mapped[datetime] = mapped_column(DateTime, default=now)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MessageVersion(Base):
    """Предыдущие версии текста отредактированного сообщения."""

    __tablename__ = "message_versions"

    id: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    message_pk: Mapped[int] = mapped_column(PK, ForeignKey("saved_messages.id", ondelete="CASCADE"), index=True)
    text: Mapped[str | None] = mapped_column(EncText, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Bookmark(Base):
    """«Мои важные»: сообщения, которые владелец отметил."""

    __tablename__ = "bookmarks"
    __table_args__ = (UniqueConstraint("owner_id", "message_pk", name="uq_bookmark"),)

    id: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, index=True)
    message_pk: Mapped[int] = mapped_column(PK, ForeignKey("saved_messages.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AutoReplyLog(Base):
    """Когда автоответчик последний раз отвечал в этом чате (чтобы не спамить)."""

    __tablename__ = "autoreply_log"

    owner_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class MutedChat(Base):
    """Заглушённые собеседники (.мут): их новые сообщения удаляются, бот в этом чате молчит. Копии сообщений сохраняются."""

    __tablename__ = "muted_chats"

    owner_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AiLog(Base):
    """Ответы ИИ: для лимитов и чтобы не принять собственный ответ бота за сообщение владельца."""

    __tablename__ = "ai_log"
    __table_args__ = (Index("ix_ai_owner_chat_time", "owner_id", "chat_id", "created_at"),)

    id: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(BigInteger)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Promo(Base):
    __tablename__ = "promos"

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    percent: Mapped[int] = mapped_column(Integer)
    max_uses: Mapped[int] = mapped_column(Integer, default=0)  # 0 = без лимита
    used: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AdventClaim(Base):
    """Открытая дверца адвент-календаря: одна на пользователя в день и год."""

    __tablename__ = "advent_claims"
    __table_args__ = (UniqueConstraint("user_id", "year", "day", name="uq_advent_user_day"),)

    id: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    year: Mapped[int] = mapped_column(Integer)
    day: Mapped[int] = mapped_column(Integer)
    days: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class UserPromo(Base):
    """Промокод, который пользователь применил и ещё не использовал."""

    __tablename__ = "user_promos"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(64))


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(PK, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    plan: Mapped[str] = mapped_column(String(16))
    gift_to: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    gift_token: Mapped[str | None] = mapped_column(String(32), nullable=True)
    gift_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    method: Mapped[str] = mapped_column(String(16))  # stars | crypto
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8))  # XTR | USD
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | paid | expired
    external_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    promo_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MediaId(Base):
    """file_id баннеров: после перезапуска не загружаем картинки заново."""

    __tablename__ = "media_ids"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    file_id: Mapped[str] = mapped_column(String(256))


# PostgreSQL: пул побольше, обновы Telegram обрабатываются параллельно и не должны ждать свободного соединения
_POOL = {"pool_size": 10, "max_overflow": 20, "pool_recycle": 1800} if DATABASE_URL.startswith("postgres") else {}
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True, **_POOL)
Session = async_sessionmaker(engine, expire_on_commit=False)


def _add_missing_columns(sync_conn) -> None:
    """Лёгкая миграция: новые колонки моделей добавляются в уже существующие таблицы."""
    insp = inspect(sync_conn)
    prep = sync_conn.dialect.identifier_preparer
    pg = sync_conn.dialect.name == "postgresql"
    for table in Base.metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in have:
                continue
            ddl = (f"ALTER TABLE {prep.quote(table.name)} ADD COLUMN {prep.quote(col.name)} "
                   f"{col.type.compile(dialect=sync_conn.dialect)}")
            d = col.default
            if d is not None and getattr(d, "is_scalar", False):
                v = d.arg
                if isinstance(v, bool):
                    lit = ("TRUE" if v else "FALSE") if pg else str(int(v))
                elif isinstance(v, (int, float)):
                    lit = str(v)
                elif isinstance(v, str):
                    lit = "'" + v.replace("'", "''") + "'"
                else:
                    lit = None
                if lit is not None:
                    ddl += f" DEFAULT {lit}"
            sync_conn.execute(text(ddl))


# колонки, которые стали шифроваться: у зашифрованного значения длина больше, поэтому в PostgreSQL расширяем до TEXT
_WIDEN = [("business_chats", "name"), ("business_chats", "username"), ("saved_messages", "sender_name")]
_INDEXES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_gift_token ON users (gift_token)",
    "CREATE INDEX IF NOT EXISTS ix_saved_owner_chat_id ON saved_messages (owner_id, chat_id, id)",
    "CREATE INDEX IF NOT EXISTS ix_saved_owner_id ON saved_messages (owner_id, id)",
    "CREATE INDEX IF NOT EXISTS ix_saved_date ON saved_messages (date)",
    "CREATE INDEX IF NOT EXISTS ix_users_connection_id ON users (connection_id)",
]


def _widen_columns(sync_conn) -> None:
    if sync_conn.dialect.name != "postgresql":  # SQLite длину строк не проверяет
        return
    insp = inspect(sync_conn)
    for table, column in _WIDEN:
        if not insp.has_table(table):
            continue
        for col in insp.get_columns(table):
            if col["name"] == column and getattr(col["type"], "length", None):
                sync_conn.execute(text(f'ALTER TABLE "{table}" ALTER COLUMN "{column}" TYPE TEXT'))


def _ensure_indexes(sync_conn) -> None:
    for ddl in _INDEXES:
        sync_conn.execute(text(ddl))


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)
        await conn.run_sync(_widen_columns)
        await conn.run_sync(_ensure_indexes)
        await conn.execute(update(User).where(User.autoreply_on.is_(True) | User.ai_on.is_(True))
                           .values(autoreply_on=False, ai_on=False))


async def touch_user(s, tg_user, ref: int | None = None, source: str | None = None) -> User:
    """ref: ID пригласившего (из ссылки t.me/бот?start=ref_ID). Учитывается только при первом знакомстве с пользователем."""
    u = await s.get(User, tg_user.id)
    if u is None:
        u = User(id=tg_user.id, source_tag=source)
        if ref and ref != tg_user.id and await s.get(User, ref) is not None:
            u.referred_by = ref
        s.add(u)
    u.username = tg_user.username
    u.first_name = tg_user.first_name or ""
    await s.flush()
    return u


async def find_user(s, query: str) -> User | None:
    query = query.strip().lstrip("@")
    if query.isdigit():
        return await s.scalar(select(User).where(User.id == int(query)).with_for_update())
    res = await s.execute(select(User).where(func.lower(User.username) == query.lower()).with_for_update())
    return res.scalars().first()


def grant_days(u: User, days: int) -> None:
    """Добавляет дни Premium к текущему сроку (или отсчитывает от сегодня, если срок вышел)."""
    base = u.premium_until if u.premium_until and u.premium_until > now() else now()
    u.premium_until = base + timedelta(days=days)


def grant_premium(u: User, plan: str) -> None:
    days = PLANS[plan][1]
    if days is None:
        u.premium_forever = True
        return
    grant_days(u, days)


def revoke_premium(u: User) -> None:
    u.premium_forever = False
    u.premium_until = None


def revoke_plan(u: User, plan: str) -> None:
    """Снимает только срок, который дал этот тариф (для возврата платежа), а не весь Premium."""
    days = PLANS[plan][1]
    if days is None:
        u.premium_forever = False
        return
    if u.premium_until:
        u.premium_until -= timedelta(days=days)
        if u.premium_until <= now():
            u.premium_until = None
