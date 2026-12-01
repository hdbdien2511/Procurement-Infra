FROM node:22-slim AS build
ARG APP_DIR
ARG BASE_PATH=/
WORKDIR /src
COPY . .
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
WORKDIR /src/${APP_DIR}
ENV VITE_BASE_PATH=${BASE_PATH}
RUN npm run build

FROM nginx:1.27-alpine
ARG APP_DIR
ARG BASE_PATH=/
COPY --from=build /src/${APP_DIR}/dist /usr/share/nginx/html${BASE_PATH}
RUN printf 'server {\n  listen 80;\n  root /usr/share/nginx/html;\n  location %s {\n    try_files $uri $uri/ %sindex.html;\n  }\n}\n' "${BASE_PATH}" "${BASE_PATH}" > /etc/nginx/conf.d/default.conf
EXPOSE 80
