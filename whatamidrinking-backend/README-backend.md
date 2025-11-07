# WhatAmIDrinking? - Backend README

## Prerequisites
- Python 3.8+
- pip

## Setup (Linux / macOS / Windows WSL)
1. Clone project and cd into backend folder (where app.py exists).
2. Create and activate a virtual environment:
   python3 -m venv venv
   source venv/bin/activate   # macOS/Linux
   venv\Scripts\activate      # Windows

3. Install requirements:
   pip install -r requirements.txt

4. Ensure `data/alcohols.json` exists (sample provided in repo/data)

5. Initialize the database:
   python app.py --init-db
   (To force rebuild: python app.py --init-db --drop-db)

6. Run the server:
   python app.py
   By default server runs on http://0.0.0.0:5000

## API quick examples (use curl)

### Create a party
curl -X POST http://localhost:5000/api/party -H "Content-Type: application/json" -d '{"name":"Friday Bash","organiser_name":"Anil"}'

Expected response: 201 Created
{
  "id": 1,
  "code": "ABC123",
  "link": "/party/ABC123",
  "name": "Friday Bash",
  "organiser_name": "Anil",
  "created_at": "2025-..."
}

### Get party (info + members)
curl http://localhost:5000/api/party/ABC123

### Join party
curl -X POST http://localhost:5000/api/party/ABC123/join -H "Content-Type: application/json" -d '{"name":"Mohit","avatar":null}'

Response:
{ "member_id": 2, "user_id": 3, "party_code": "ABC123" }

### Save preferences (member chooses up to 3 alcohol ids)
curl -X POST http://localhost:5000/api/party/ABC123/preferences -H "Content-Type: application/json" -d '{"member_id":2,"prefs":[1,2,3]}'

### Allocate (organiser runs allocation)
curl -X POST http://localhost:5000/api/party/ABC123/allocate

### Compute bill (individual)
curl -X POST http://localhost:5000/api/party/ABC123/compute-bill -H "Content-Type: application/json" -d '{"split":"individual"}'

### Compute bill (equal)
curl -X POST http://localhost:5000/api/party/ABC123/compute-bill -H "Content-Type: application/json" -d '{"split":"equal"}'

## Notes
- CORS is enabled for development. In production, restrict allowed origins.
- No heavy auth: user creation is simple. The user_id can be reused if same name+avatar found.
- Party code is short (6-char). Do not use for secure transfers.
