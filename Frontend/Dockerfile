# Stage 1: Build the Angular app using Node v24.22.1
FROM node:24.22.1-alpine AS build

WORKDIR /app

# Copy dependency definitions first for layer caching
COPY package*.json ./
RUN npm install

# Copy the rest of the frontend source code
COPY . .

# Build the Angular application for production
RUN npm run build

# Stage 2: Serve the app using Nginx
FROM nginx:alpine

# Copy built static files from the build stage to Nginx web root
# Note: Check your Angular dist folder name if it's nested under a project name subfolder
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]