#!/bin/sh
# Chạy một lần khi Postgres khởi tạo: database riêng cho Langfuse.
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE langfuse"
