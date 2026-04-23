docker compose up


docker compose down && docker compose up -d --build && docker compose logs -f


docker compose up -d --force-recreate --build mcp-rag scheduling-api mcp-ocr && docker compose logs -f mcp-rag scheduling-api mcp-ocr