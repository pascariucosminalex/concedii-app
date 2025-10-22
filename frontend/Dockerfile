FROM nginx:1.29.2-alpine

RUN apk update && apk upgrade --no-cache

WORKDIR /usr/share/nginx/html

# Copiază frontend (html, css, js) în container
COPY . /usr/share/nginx/html

# Suprascrie config-ul default NGINX cu cel personalizat
COPY nginx/nginx.conf /etc/nginx/conf.d/default.conf
