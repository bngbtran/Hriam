"""file bai giang tai len va cac muc trich duoc

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('media_imports',
    sa.Column('filename', sa.String(length=255), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('source', sa.String(length=500), nullable=True),
    sa.Column('license', sa.String(length=120), nullable=True),
    sa.Column('consent', sa.Boolean(), nullable=False),
    sa.Column('status', sa.Enum('queued', 'running', 'ready', 'failed', 'cancelled', name='media_import_status', native_enum=False), nullable=False),
    sa.Column('step', sa.String(length=20), nullable=True),
    sa.Column('progress', sa.Float(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('duration_s', sa.Float(), nullable=True),
    sa.Column('has_audio', sa.Boolean(), nullable=False),
    sa.Column('slides', sa.JSON(), nullable=False),
    sa.Column('speech', sa.JSON(), nullable=False),
    sa.Column('versions', sa.JSON(), nullable=False),
    sa.Column('uploaded_by', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['uploaded_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('sha256')
    )
    with op.batch_alter_table('media_imports', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_media_imports_status'), ['status'], unique=False)

    op.create_table('media_items',
    sa.Column('import_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('slide', sa.Integer(), nullable=True),
    sa.Column('ocr_text', sa.Text(), nullable=True),
    sa.Column('ocr_conf', sa.Float(), nullable=True),
    sa.Column('ede_suggested', sa.Text(), nullable=True),
    sa.Column('vi_suggested', sa.Text(), nullable=True),
    sa.Column('pairing', sa.String(length=12), nullable=False),
    sa.Column('hits', sa.JSON(), nullable=False),
    sa.Column('ede', sa.Text(), nullable=False),
    sa.Column('vi', sa.Text(), nullable=False),
    sa.Column('start_s', sa.Float(), nullable=True),
    sa.Column('end_s', sa.Float(), nullable=True),
    sa.Column('status', sa.Enum('pending', 'approved', 'rejected', name='media_item_status', native_enum=False), nullable=False),
    sa.Column('clip_id', sa.Uuid(), nullable=True),
    sa.Column('suggestion_id', sa.Uuid(), nullable=True),
    sa.Column('reviewed_by', sa.Uuid(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(start_s IS NULL) = (end_s IS NULL) AND (start_s IS NULL OR end_s > start_s)', name='media_item_span'),
    sa.ForeignKeyConstraint(['clip_id'], ['audio_clips.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['import_id'], ['media_imports.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['suggestion_id'], ['suggestions.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('media_items', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_media_items_import_id'), ['import_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_media_items_status'), ['status'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('media_items', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_media_items_status'))
        batch_op.drop_index(batch_op.f('ix_media_items_import_id'))

    op.drop_table('media_items')
    with op.batch_alter_table('media_imports', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_media_imports_status'))

    op.drop_table('media_imports')
