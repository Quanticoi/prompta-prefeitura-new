FROM node:22.12.0-alpine3.21 AS build
WORKDIR /web
COPY package*.json ./
RUN npm ci
COPY *.ts *.tsx *.css *.html tsconfig.json ./
COPY public ./public
RUN npm run build
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist/ /usr/share/nginx/html/

