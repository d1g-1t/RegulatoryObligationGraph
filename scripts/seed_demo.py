import asyncio
import os
from datetime import date
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import func, select

from obligation_graph.application import acts, assets, obligations
from obligation_graph.application.accounts import ensure_tenant, ensure_user
from obligation_graph.application.context import Context
from obligation_graph.application.dto import (
    ActIn,
    ActLinkIn,
    AssetIn,
    AssetLinkIn,
    DueRuleIn,
    MappingIn,
    ObligationIn,
    ObligationLinkIn,
    VersionIn,
)
from obligation_graph.core.clock import Clock
from obligation_graph.core.config import Settings, get_settings
from obligation_graph.core.security import Principal
from obligation_graph.domain.lifecycle import Role
from obligation_graph.infrastructure.cache import Cache
from obligation_graph.infrastructure.db.models import Act
from obligation_graph.infrastructure.db.session import make_engine, make_sessionmaker

DEMO_TENANT = UUID("00000000-0000-4000-8000-000000000001")
DEMO_USERS = (
    ("admin@demo.example", "Администратор (демо)", Role.ADMIN),
    ("officer@demo.example", "Комплаенс-офицер (демо)", Role.COMPLIANCE_OFFICER),
    ("owner@demo.example", "Владелец контроля (демо)", Role.CONTROL_OWNER),
    ("auditor@demo.example", "Аудитор (демо)", Role.AUDITOR),
)

LAW = """
Статья 1. Предмет регулирования
Настоящий закон устанавливает требования к учебным поднадзорным организациям.
Статья 5. Обязанности поднадзорной организации
1. Поднадзорная организация обязана утвердить политику управления рисками в течение 30 дней.
2. Поднадзорная организация обязана назначить ответственное лицо.
Статья 9. Ответственность
За нарушение применяется предупреждение.
"""

RESOLUTION = """
Утвердить порядок представления отчётности.
1. Поднадзорная организация представляет отчёт о рисках ежеквартально в электронной форме.
2. Отчёт должен содержать сведения о контролях.
"""

LETTER = """
1. Политика управления рисками может быть утверждена приказом руководителя.
"""


async def seed(settings: Settings, password: str) -> dict[str, int]:
    engine = make_engine(settings.database_url)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        async with make_sessionmaker(engine)() as session:
            await ensure_tenant(session, DEMO_TENANT, "Учебная организация (демо)")
            users = {
                email: await ensure_user(session, DEMO_TENANT, email, name, role, password)
                for email, name, role in DEMO_USERS
            }
            existing = (await session.execute(select(func.count()).where(Act.tenant_id == DEMO_TENANT))).scalar_one()
            if existing:
                await session.commit()
                return {"users": len(users), "acts": 0}
            admin = users["admin@demo.example"]
            ctx = Context(
                session, Cache(redis), Clock(settings.timezone), settings, Principal(admin.id, DEMO_TENANT, Role.ADMIN)
            )
            law = await acts.create_act(
                ctx,
                ActIn(
                    kind="FEDERAL_LAW",
                    title="Федеральный закон «Об учебном надзоре» (вымышленный)",
                    issuer="Федеральное Собрание",
                ),
            )
            await acts.add_version(
                ctx,
                law.id,
                VersionIn(
                    label="исходная", text=LAW, published_on=date(2026, 5, 29), stated_effective_date=date(2026, 9, 1)
                ),
            )
            res = await acts.create_act(
                ctx,
                ActIn(
                    kind="GOVERNMENT_RESOLUTION",
                    title="Постановление о порядке отчётности (вымышленное)",
                    issuer="Правительство РФ",
                    expires_on=date(2032, 9, 1),
                ),
            )
            await acts.add_version(
                ctx,
                res.id,
                VersionIn(
                    label="исходная",
                    text=RESOLUTION,
                    published_on=date(2026, 8, 20),
                    stated_effective_date=date(2026, 9, 1),
                ),
            )
            letter = await acts.create_act(
                ctx,
                ActIn(
                    kind="OFFICIAL_CLARIFICATION",
                    title="Письмо о политике рисков (вымышленное)",
                    issuer="Учебный надзор",
                ),
            )
            await acts.add_version(
                ctx, letter.id, VersionIn(label="письмо", text=LETTER, published_on=date(2026, 9, 10))
            )
            await acts.link_acts(ctx, law.id, ActLinkIn(target_act_id=res.id, relation="EMPOWERS"))
            await acts.link_acts(ctx, letter.id, ActLinkIn(target_act_id=law.id, relation="CLARIFIES"))
            policy = await obligations.create(
                ctx,
                ObligationIn(
                    act_id=law.id,
                    provision_key="ст. 5 ч. 1",
                    title="Утвердить политику управления рисками",
                    addressee="Поднадзорная организация",
                    required_action="Утвердить политику приказом руководителя",
                    lead_time_days=10,
                ),
            )
            report = await obligations.create(
                ctx,
                ObligationIn(
                    act_id=res.id,
                    provision_key="п. 1",
                    title="Ежеквартальный отчёт о рисках",
                    addressee="Поднадзорная организация",
                    required_action="Направить отчёт в электронной форме",
                    due_rule=DueRuleIn(kind="PERIODIC", period="QUARTER", day_of_following_month=30),
                ),
            )
            await obligations.add_prerequisite(
                ctx, policy["obligation"].id, ObligationLinkIn(other_id=report["obligation"].id)
            )
            control = await assets.create_asset(
                ctx, AssetIn(kind="CONTROL", name="Ежегодный пересмотр политики рисков")
            )
            document = await assets.create_asset(ctx, AssetIn(kind="POLICY", name="Политика управления рисками"))
            await assets.link_assets(
                ctx, control.id, AssetLinkIn(target_asset_id=document.id, relation="DOCUMENTED_IN")
            )
            await obligations.map_asset(
                ctx,
                policy["obligation"].id,
                MappingIn(asset_id=control.id, rationale="контроль обеспечивает утверждение"),
            )
            await session.commit()
            return {"users": len(users), "acts": 3}
    finally:
        await redis.aclose()
        await engine.dispose()


def main() -> None:
    print(asyncio.run(seed(get_settings(), os.environ.get("ROG_DEMO_PASSWORD", "demo-password"))))


if __name__ == "__main__":
    main()
