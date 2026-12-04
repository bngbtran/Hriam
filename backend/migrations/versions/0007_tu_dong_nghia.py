"""bang tu dong nghia tieng viet

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('vi_synonyms',
    sa.Column('group_name', sa.String(length=60), nullable=False),
    sa.Column('group_key', sa.String(length=60), nullable=False),
    sa.Column('word', sa.String(length=60), nullable=False),
    sa.Column('word_key', sa.String(length=60), nullable=False),
    sa.Column('region', sa.String(length=60), nullable=False),
    sa.Column('usage', sa.Enum('always', 'depends', name='synonym_usage', native_enum=False), nullable=False),
    sa.Column('other_meaning', sa.Text(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('source', sa.String(length=255), nullable=False),
    sa.Column('status', sa.Enum('pending', 'approved', 'rejected', name='synonym_status', native_enum=False), nullable=False),
    sa.Column('reviewed_by', sa.String(length=120), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('group_key', 'word_key', name='vi_synonym_once_per_group')
    )
    with op.batch_alter_table('vi_synonyms', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_vi_synonyms_group_key'), ['group_key'], unique=False)
        batch_op.create_index(batch_op.f('ix_vi_synonyms_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_vi_synonyms_word_key'), ['word_key'], unique=False)


def downgrade() -> None:
    op.drop_table('vi_synonyms')
