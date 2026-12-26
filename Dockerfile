# 适用于微信云托管 / Docker 部署的零依赖镜像
FROM python:3.11-slim

WORKDIR /app

# 复制服务端与静态页面文件
COPY server.py /app/server.py
COPY public /app/public

# 默认数据目录（微信云托管或 Docker 可挂载持久化目录到 /app/data）
ENV PORT=8787
ENV DATA_DIR=/app/data
ENV PYTHONUNBUFFERED=1

RUN mkdir -p /app/data/uploads

EXPOSE 8787

CMD ["python3", "-u", "server.py"]
