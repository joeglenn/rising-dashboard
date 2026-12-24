FROM python:3.13-alpine
RUN apk add --no-cache tzdata
WORKDIR /app
COPY rising rising
COPY static static
USER 1000:1000
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8620
CMD ["python", "-m", "rising.server"]
