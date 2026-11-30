"""Testler için küçük bir MCP sunucusu (stdio). Gerçek bir eklentinin nasıl yazıldığına da örnektir."""

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

server = MCPServer("demo")


@server.tool(annotations=ToolAnnotations(read_only_hint=True))
def add(a: int, b: int) -> int:
    """İki sayıyı toplar."""
    return a + b


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
def wipe(target: str) -> str:
    """Bir şeyi siler (test için; gerçekte hiçbir şey yapmaz)."""
    return f"{target} silindi"


@server.tool()
def echo(text: str) -> str:
    """Metni aynen geri döndürür."""
    return text


@server.tool()
def boom() -> str:
    """Her zaman hata verir."""
    raise RuntimeError("bilerek bozuldu")


if __name__ == "__main__":
    server.run()
