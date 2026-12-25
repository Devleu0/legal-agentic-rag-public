"""Check that the Claude key in .env works: one tiny Messages API call (max 32 output
tokens) through the same client and settings the app uses.

    python scripts\\check_claude.py

Exit code 0 when Claude answered, 1 otherwise. Never prints the key.
"""

import sys
import time

from legal_agentic_rag import llm
from legal_agentic_rag.config import get_settings


def main() -> int:
    settings = get_settings()
    key = settings.anthropic_api_key
    if not (key or llm.has_key()):
        print("ANTHROPIC_API_KEY가 비어 있습니다. .env에 키를 넣고 다시 실행하세요.")
        return 1
    if key and not key.startswith("sk-ant-"):
        print("경고: 키가 sk-ant- 로 시작하지 않습니다. 따옴표나 공백이 섞였는지 확인하세요.")

    model = settings.chat_model
    print(f"모델: {model} (답변 {settings.answer_model_name}, 근거 확인 {settings.verify_model_name})")
    started = time.monotonic()
    try:
        message = llm.create(
            llm.make_client(key),
            model,
            [{"role": "user", "content": "한 단어로만 답하세요: 대한민국의 수도는?"}],
            max_tokens=32,
        )
    except Exception as error:  # the SDK's auth/permission/not-found errors all land here
        print(f"실패: {type(error).__name__}: {error}")
        return 1
    usage = getattr(message, "usage", None)
    print(f"응답: {llm.text_of(message)!r}  ({time.monotonic() - started:.1f}초)")
    print(f"실제 응답 모델: {getattr(message, 'model', '?')}")
    if usage:
        print(f"토큰: 입력 {usage.input_tokens}, 출력 {usage.output_tokens}")
    print("성공: Claude 키가 동작합니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
