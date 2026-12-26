"""FastAPI app that serves BrokenPress over OpenEnv's HTTP and WebSocket protocol."""

from openenv.core.env_server.http_server import create_app

try:
    from ..models import BrokenPressAction, BrokenPressObservation
    from .environment import BrokenPressEnvironment
except ImportError:
    from models import BrokenPressAction, BrokenPressObservation
    from server.environment import BrokenPressEnvironment

app = create_app(BrokenPressEnvironment, BrokenPressAction, BrokenPressObservation,
                 env_name="brokenpress", max_concurrent_envs=1)


def main() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
