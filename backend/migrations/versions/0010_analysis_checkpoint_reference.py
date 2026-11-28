"""Pin reused analysis responses to each consuming batch."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('analysis_batches', sa.Column('checkpoint_step_id', postgresql.UUID(as_uuid=True), nullable=True), schema='clipper')
    op.create_foreign_key('fk_analysis_batch_checkpoint', 'analysis_batches', 'job_steps', ['checkpoint_step_id'], ['id'], source_schema='clipper', referent_schema='clipper')


def downgrade():
    op.drop_constraint('fk_analysis_batch_checkpoint', 'analysis_batches', schema='clipper', type_='foreignkey')
    op.drop_column('analysis_batches', 'checkpoint_step_id', schema='clipper')
