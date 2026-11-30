#!/usr/bin/env bash
# 拉取 RAGFlow v0.27.2 全套镜像（国内加速），并 tag 回 docker-compose 期望的原名。
# 这样官方 docker compose 可直接使用本地镜像，无需慢速直连 Docker Hub。
set -euo pipefail

DAO="docker.m.daocloud.io"

pull_tag() {
  local proxy="$1" orig="$2"
  echo ">>> pull ${orig}"
  docker pull "${proxy}"
  docker tag "${proxy}" "${orig}"
}

# 依赖镜像（Docker Hub），经 daocloud 代理
pull_tag "${DAO}/library/elasticsearch:8.11.3"        "elasticsearch:8.11.3"
pull_tag "${DAO}/library/mysql:8.0.40"               "mysql:8.0.40"
pull_tag "${DAO}/valkey/valkey:8"                    "valkey/valkey:8"
pull_tag "${DAO}/pgsty/silo:RELEASE.2026-08-06T00-00-00Z" "pgsty/silo:RELEASE.2026-08-06T00-00-00Z"

# RAGFlow 主镜像，优先阿里云国内源（失败则回退华为云、再回退 daocloud）
RAG_ORIG="infiniflow/ragflow:v0.27.2"
if docker pull "registry.cn-hangzhou.aliyuncs.com/infiniflow/ragflow:v0.27.2"; then
  docker tag "registry.cn-hangzhou.aliyuncs.com/infiniflow/ragflow:v0.27.2" "${RAG_ORIG}"
elif docker pull "swr.cn-north-4.myhuaweicloud.com/infiniflow/ragflow:v0.27.2"; then
  docker tag "swr.cn-north-4.myhuaweicloud.com/infiniflow/ragflow:v0.27.2" "${RAG_ORIG}"
else
  pull_tag "${DAO}/infiniflow/ragflow:v0.27.2" "${RAG_ORIG}"
fi

echo "ALL_IMAGES_READY"
