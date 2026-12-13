from backend.app import create_app
from backend.config import load_config

if __name__ == "__main__":
    cfg = load_config()
    app = create_app(cfg, start_background_workers=True)
    print(f"SentinelCore Local Security Backend listening on http://{cfg.host}:{cfg.port}/api")
    app.run(host=cfg.host, port=cfg.port, debug=False, threaded=True)
