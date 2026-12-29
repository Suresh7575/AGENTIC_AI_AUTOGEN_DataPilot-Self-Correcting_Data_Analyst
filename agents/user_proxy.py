"""User Proxy: carries the person's own decision into the conversation.

The input function returns only what the person chose in the Streamlit page. There is no
default answer, so approval can never happen without a click.
"""

from autogen_agentchat.agents import UserProxyAgent
from autogen_agentchat.messages import TextMessage
from autogen_core import CancellationToken


async def relay_decision(answer: str, approve: bool, comment: str = "") -> str:
    decision = "Approved by the user." if approve else "Rejected by the user."
    if comment.strip():
        decision += f" Comment: {comment.strip()}"
    proxy = UserProxyAgent("UserProxy", description="Represents the user.", input_func=lambda _prompt: decision)
    response = await proxy.on_messages([TextMessage(content=answer, source="Reviewer")], CancellationToken())
    return response.chat_message.to_text()
