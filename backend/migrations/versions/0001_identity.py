from alembic import op
import sqlalchemy as sa

revision = '0001'
down_revision = None


def upgrade():
    op.create_table('users', sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('username', sa.String(80), nullable=False, unique=True),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), schema='clipper')
    op.create_table('sessions', sa.Column('digest', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('clipper.users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('csrf_digest', sa.String(64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False), schema='clipper')


def downgrade():
    op.drop_table('sessions', schema='clipper')
    op.drop_table('users', schema='clipper')
