from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '8548c4f6b4d8'
down_revision: Union[str, Sequence[str], None] = '03878caec249'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create referenced composite unique constraints first.
    op.create_unique_constraint(
        'uq_events_tenant_id_id',
        'events',
        ['tenant_id', 'id']
    )

    op.create_unique_constraint(
        'uq_users_tenant_id_id',
        'users',
        ['tenant_id', 'id']
    )

    # 2. Remove old individual foreign keys.
    op.drop_constraint(
        op.f('notification_preferences_user_id_fkey'),
        'notification_preferences',
        type_='foreignkey'
    )

    op.drop_constraint(
        op.f('notifications_user_id_fkey'),
        'notifications',
        type_='foreignkey'
    )

    op.drop_constraint(
        op.f('notifications_event_id_fkey'),
        'notifications',
        type_='foreignkey'
    )

    # 3. Create tenant-aware composite foreign keys.
    op.create_foreign_key(
        'fk_preferences_tenant_user',
        'notification_preferences',
        'users',
        ['tenant_id', 'user_id'],
        ['tenant_id', 'id'],
        ondelete='CASCADE'
    )

    op.create_foreign_key(
        'fk_notifications_tenant_user',
        'notifications',
        'users',
        ['tenant_id', 'user_id'],
        ['tenant_id', 'id'],
        ondelete='CASCADE'
    )

    op.create_foreign_key(
        'fk_notifications_tenant_event',
        'notifications',
        'events',
        ['tenant_id', 'event_id'],
        ['tenant_id', 'id'],
        ondelete='CASCADE'
    )


def downgrade() -> None:
    # 1. Remove composite foreign keys first.
    op.drop_constraint(
        'fk_notifications_tenant_event',
        'notifications',
        type_='foreignkey'
    )

    op.drop_constraint(
        'fk_notifications_tenant_user',
        'notifications',
        type_='foreignkey'
    )

    op.drop_constraint(
        'fk_preferences_tenant_user',
        'notification_preferences',
        type_='foreignkey'
    )

    # 2. Restore the original individual foreign keys.
    op.create_foreign_key(
        op.f('notifications_event_id_fkey'),
        'notifications',
        'events',
        ['event_id'],
        ['id'],
        ondelete='CASCADE'
    )

    op.create_foreign_key(
        op.f('notifications_user_id_fkey'),
        'notifications',
        'users',
        ['user_id'],
        ['id'],
        ondelete='CASCADE'
    )

    op.create_foreign_key(
        op.f('notification_preferences_user_id_fkey'),
        'notification_preferences',
        'users',
        ['user_id'],
        ['id'],
        ondelete='CASCADE'
    )

    # 3. Remove parent unique constraints last.
    op.drop_constraint(
        'uq_users_tenant_id_id',
        'users',
        type_='unique'
    )

    op.drop_constraint(
        'uq_events_tenant_id_id',
        'events',
        type_='unique'
    )