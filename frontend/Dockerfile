FROM node:24-slim

WORKDIR /srv/frontend
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN chown -R node:node /srv/frontend
USER node
EXPOSE 5173
# Development server (v0.1 runs locally via Docker Compose; no production image yet).
CMD ["npm", "run", "dev"]
