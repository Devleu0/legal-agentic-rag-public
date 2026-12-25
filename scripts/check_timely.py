"""Check that the Timely GPT key in .env works: one tiny call through the same client
and settings the app uses (LLM_PROVIDER=timely), then one tool call round trip.
The model (TIMELY_CHAT_MODEL) picks the Timely address: Claude, Gemini, GPT or Solar.

    python scripts\\check_timely.py

Exit code 0 when the model answered, 1 otherwise. Never prints the key.
"""

import os
import sys
import time

os.environ.setdefault("LLM_PROVIDER", "timely")  # before config reads .env, which would not override it
from legal_agentic_rag import llm, timely  # noqa: E402
from legal_agentic_rag.config import get_settings  # noqa: E402

TOOL = {
    "name": "get_article",
    "description": "법령 조문 하나의 본문을 가져옵니다.",
    "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
}


def main() -> int:
    if llm.provider() != "timely":
        print("LLM_PROVIDER가 timely가 아닙니다. .env에서 LLM_PROVIDER=timely로 바꾸세요.")
        return 1
    key = timely.api_key()
    if not key:
        print("TIMELYGPT_API_KEY가 비어 있습니다. .env에 키를 넣고 다시 실행하세요.")
        return 1
    if key != key.strip() or key.startswith(("'", '"')):
        print("경고: 키에 공백이나 따옴표가 섞여 있는 것 같습니다.")

    settings = get_settings()
    model = settings.chat_model
    print(f"모델: {model} → {timely.base_url(timely.route(model))} (답변 {settings.answer_model_name}, 근거 확인 {settings.verify_model_name})")
    client = llm.make_client()
    started = time.monotonic()
    try:
        message = llm.create(client, model, [{"role": "user", "content": "한 단어로만 답하세요: 대한민국의 수도는?"}], max_tokens=64)
        print(f"응답: {llm.text_of(message)!r}  ({time.monotonic() - started:.1f}초)")
        print(f"실제 응답 모델: {message.model}  토큰: 입력 {message.usage.input_tokens}, 출력 {message.usage.output_tokens}")

        messages = [{"role": "user", "content": "주택임대차보호법 제3조 본문을 get_article 도구로 가져오세요."}]
        first = llm.create(client, model, messages, tools=[TOOL], max_tokens=512)
        calls = [block for block in first.content if block.type == "tool_use"]
        if not calls:
            print(f"도구 호출: 모델이 도구를 부르지 않았습니다 (stop_reason={first.stop_reason}). 평가용 도구 루프에서 문제가 될 수 있습니다.")
        else:
            messages += [
                {"role": "assistant", "content": first.content},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": calls[0].id, "content": "제3조(대항력 등) ① 임대차는 그 등기가 없는 경우에도 ..."}]},
            ]
            second = llm.create(client, model, messages, tools=[TOOL], max_tokens=256)
            print(f"도구 호출: {calls[0].name}({calls[0].input}) -> 후속 응답 {len(llm.text_of(second))}자")
    except Exception as error:  # auth (401), credits (402), rate limit (429), unknown model (404)
        print(f"실패: {type(error).__name__}: {error}")
        return 1
    print("성공: Timely GPT 키가 동작합니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
