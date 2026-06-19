## Deployment

1. Push this repository to GitHub.
2. Create a new Web Service on Render and connect the repository.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn --worker-class gthread --threads 4 --timeout 120 run:app`

### Notes

- This project is deployed on Render's free tier. Uploaded files and generated outputs are temporary and may be cleared when the service restarts.
- For production deployments, file storage should be moved to cloud storage and job data should be stored in a database.