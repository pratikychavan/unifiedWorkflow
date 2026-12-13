import json, sys

def run(inputs):
    return {
        "score": 0.91,
        "status": "ok",
        "prior_status": inputs.get("prior_status"),
        "model_name": inputs.get("model_name"),
    }

if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout)
