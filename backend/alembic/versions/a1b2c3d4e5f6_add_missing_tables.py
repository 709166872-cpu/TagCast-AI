"""add missing system, evaluation, and notification tables

Revision ID: a1b2c3d4e5f6
Revises: 870dbf32fb77
Create Date: 2026-05-31 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'a1b2c3d4e5f6'
down_revision = '870dbf32fb77'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- system_settings ---
    op.create_table('system_settings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=100), nullable=False),
        sa.Column('value', sa.JSON(), nullable=True),
        sa.Column('description', sa.String(length=500), nullable=True),
        sa.Column('updated_by', sa.Integer(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['updated_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_system_settings_id'), 'system_settings', ['id'], unique=False)
    op.create_index(op.f('ix_system_settings_key'), 'system_settings', ['key'], unique=True)

    # --- notification_rules ---
    op.create_table('notification_rules',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('event_type', sa.String(length=50), nullable=False),
        sa.Column('channel', sa.String(length=20), server_default='in_app', nullable=True),
        sa.Column('config', sa.JSON(), nullable=True),
        sa.Column('enabled', sa.Boolean(), server_default=sa.text('true'), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_notification_rules_id'), 'notification_rules', ['id'], unique=False)

    # --- operation_logs ---
    op.create_table('operation_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('action', sa.String(length=50), nullable=False),
        sa.Column('resource_type', sa.String(length=50), nullable=False),
        sa.Column('resource_id', sa.Integer(), nullable=True),
        sa.Column('detail', sa.JSON(), nullable=True),
        sa.Column('ip_address', sa.String(length=50), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_operation_logs_id'), 'operation_logs', ['id'], unique=False)
    op.create_index('ix_operation_logs_created_at', 'operation_logs', ['created_at'], unique=False)
    op.create_index('ix_operation_logs_user_created', 'operation_logs', ['user_id', 'created_at'], unique=False)

    # --- api_keys ---
    op.create_table('api_keys',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('key_hash', sa.String(length=255), nullable=False),
        sa.Column('prefix', sa.String(length=10), nullable=False),
        sa.Column('scopes', sa.JSON(), nullable=True),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_api_keys_id'), 'api_keys', ['id'], unique=False)
    op.create_index('ix_api_keys_key_hash', 'api_keys', ['key_hash'], unique=True)

    # --- storage_configs ---
    op.create_table('storage_configs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('type', sa.String(length=20), nullable=False),
        sa.Column('config', sa.JSON(), nullable=True),
        sa.Column('is_default', sa.Boolean(), server_default=sa.text('false'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_storage_configs_id'), 'storage_configs', ['id'], unique=False)

    # --- evaluation_tasks ---
    op.create_table('evaluation_tasks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('model_name', sa.String(length=200), nullable=False),
        sa.Column('model_version', sa.String(length=50), nullable=True),
        sa.Column('model_type', sa.String(length=50), nullable=True),
        sa.Column('dataset_id', sa.Integer(), nullable=True),
        sa.Column('eval_type', sa.String(length=20), server_default='auto', nullable=True),
        sa.Column('status', sa.String(length=20), server_default='pending', nullable=True),
        sa.Column('overall_score', sa.Float(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('report_path', sa.String(length=500), nullable=True),
        sa.Column('metrics', sa.JSON(), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['dataset_id'], ['datasets.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_evaluation_tasks_id'), 'evaluation_tasks', ['id'], unique=False)

    # --- eval_reports ---
    op.create_table('eval_reports',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('evaluation_id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('content', sa.JSON(), nullable=True),
        sa.Column('file_path', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['evaluation_id'], ['evaluation_tasks.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_eval_reports_id'), 'eval_reports', ['id'], unique=False)

    # --- model_versions ---
    op.create_table('model_versions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('model_name', sa.String(length=200), nullable=False),
        sa.Column('base_model', sa.String(length=200), nullable=True),
        sa.Column('version', sa.String(length=50), nullable=False),
        sa.Column('eval_score', sa.Float(), nullable=True),
        sa.Column('status', sa.String(length=20), server_default='registered', nullable=True),
        sa.Column('file_path', sa.String(length=500), nullable=True),
        sa.Column('config', sa.JSON(), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('deployed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_model_versions_id'), 'model_versions', ['id'], unique=False)
    op.create_index('ix_model_versions_model_name', 'model_versions', ['model_name'], unique=False)

    # --- Add indexes on frequently-queried foreign keys ---
    op.create_index('ix_annotation_tasks_annotator_id', 'annotation_tasks', ['annotator_id'], unique=False)
    op.create_index('ix_annotation_tasks_project_id', 'annotation_tasks', ['project_id'], unique=False)
    op.create_index('ix_annotation_tasks_status', 'annotation_tasks', ['status'], unique=False)
    op.create_index('ix_dataset_samples_dataset_id', 'dataset_samples', ['dataset_id'], unique=False)
    op.create_index('ix_dataset_files_dataset_id', 'dataset_files', ['dataset_id'], unique=False)
    op.create_index('ix_project_members_project_id', 'project_members', ['project_id'], unique=False)
    op.create_index('ix_review_records_task_id', 'review_records', ['task_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_review_records_task_id', table_name='review_records')
    op.drop_index('ix_project_members_project_id', table_name='project_members')
    op.drop_index('ix_dataset_files_dataset_id', table_name='dataset_files')
    op.drop_index('ix_dataset_samples_dataset_id', table_name='dataset_samples')
    op.drop_index('ix_annotation_tasks_status', table_name='annotation_tasks')
    op.drop_index('ix_annotation_tasks_project_id', table_name='annotation_tasks')
    op.drop_index('ix_annotation_tasks_annotator_id', table_name='annotation_tasks')

    op.drop_index('ix_model_versions_model_name', table_name='model_versions')
    op.drop_index(op.f('ix_model_versions_id'), table_name='model_versions')
    op.drop_table('model_versions')

    op.drop_index(op.f('ix_eval_reports_id'), table_name='eval_reports')
    op.drop_table('eval_reports')

    op.drop_index(op.f('ix_evaluation_tasks_id'), table_name='evaluation_tasks')
    op.drop_table('evaluation_tasks')

    op.drop_index(op.f('ix_storage_configs_id'), table_name='storage_configs')
    op.drop_table('storage_configs')

    op.drop_index('ix_api_keys_key_hash', table_name='api_keys')
    op.drop_index(op.f('ix_api_keys_id'), table_name='api_keys')
    op.drop_table('api_keys')

    op.drop_index(op.f('ix_operation_logs_id'), table_name='operation_logs')
    op.drop_index('ix_operation_logs_user_created', table_name='operation_logs')
    op.drop_index('ix_operation_logs_created_at', table_name='operation_logs')
    op.drop_table('operation_logs')

    op.drop_index(op.f('ix_notification_rules_id'), table_name='notification_rules')
    op.drop_table('notification_rules')

    op.drop_index(op.f('ix_system_settings_key'), table_name='system_settings')
    op.drop_index(op.f('ix_system_settings_id'), table_name='system_settings')
    op.drop_table('system_settings')
