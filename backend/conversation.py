from dataclasses import dataclass, field


@dataclass
class Conversation:
    max_turns: int = 20
    messages: list[dict[str, str]] = field(default_factory=list)

    def add_user_message(self, content: str) -> None:
        self.messages.append({"role": "user", "content": content})
        self._trim()

    def add_assistant_message(self, content: str) -> None:
        self.messages.append({"role": "assistant", "content": content})

    def build_prompt(self, system_prompt: str) -> str:
        """Format the full conversation as a ChatML prompt for phi3:mini.
        If you switch to a different model later (llama3.2, qwen2.5, etc.)
        you'll need to adjust this format to match that model's chat template.
        """
        parts = [f"<|system|>\n{system_prompt}<|end|>"]
        for msg in self.messages:
            parts.append(f"<|{msg['role']}|>\n{msg['content']}<|end|>")
        parts.append("<|assistant|>")
        return "\n".join(parts)

    def clear(self) -> None:
        self.messages.clear()

    def _trim(self) -> None:
        """Keep only the most recent max_turns exchanges (pairs of messages)."""
        max_messages = self.max_turns * 2
        if len(self.messages) > max_messages:
            self.messages = self.messages[-max_messages:]