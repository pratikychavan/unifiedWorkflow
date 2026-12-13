"""Minimal UDF using warpdrive (copy into a package as main.py)."""

from warpdrive import client, load_inputs, save_outputs


def run(inputs: dict) -> dict:
    # Optional: pull registry metadata from the web app
    # asset = client().get_data_asset("my-table")
    return {
        "status": "ok",
        "echo": inputs,
        "platform": client().health().get("service"),
    }


if __name__ == "__main__":
    save_outputs(run(load_inputs()))
