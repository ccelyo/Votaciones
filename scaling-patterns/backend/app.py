import os, socket, time, random
from flask import Flask, jsonify

app = Flask(__name__)

# Each container resolves its own hostname at startup.
# When Docker Compose creates multiple replicas, each gets
# a unique container name (backend_1, backend_2, backend_3).
INSTANCE_ID = socket.gethostname()

@app.route("/api/hello")
def hello():
    # Simulate variable processing time (50–300 ms)
    # to make least_conn behaviour observable.
    delay = random.uniform(0.05, 0.30)
    time.sleep(delay)
    return jsonify({
        "instance": INSTANCE_ID,
        "message": "Hello from the backend pool!",
        "processing_ms": round(delay * 1000, 1)
    })

@app.route("/api/status")
def status():
    return jsonify({
        "instance": INSTANCE_ID,
        "status": "healthy"
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
