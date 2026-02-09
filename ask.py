from prompt_toolkit import PromptSession
from prompt_toolkit.key_binding import KeyBindings
from dev_agent.langgraph_agent import AIAgent

from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.syntax import Syntax
from rich.markdown import Markdown

def main():
    console = Console()
    ai_agent = AIAgent()
    bindings = KeyBindings()

    @bindings.add('enter')
    def _(event):
        event.current_buffer.validate_and_handle()

    @bindings.add('escape', 'enter')
    def _(event):
        event.current_buffer.insert_text('\n')

    session = PromptSession(key_bindings=bindings, multiline=True)

    print("--- Chat Interface ---")
    print("Type your message:")
    print("  [Enter]       -> Submit")
    print("  [Alt + Enter] -> Add New Line")
    print("  [Ctrl + D]    -> Exit")
    print("-" * 30)

    while True:
        try:
            user_input = session.prompt('User: ')
            print(f"[blue]You:[/blue] {user_input}")
            if not user_input.strip():
                continue

            last_sub_message_text = None
            
            for chunk in ai_agent.stream_chat(user_input):
                if 'root' in chunk:
                    try:
                        root_msg = chunk['root']["messages"][-1]
                        if hasattr(root_msg, 'content') and root_msg.content:
                            console.print(f"[yellow]→ Root Agent:[/yellow] Routing to {chunk['root'].get('active_agent', 'unknown')} agent", style="dim")
                    except Exception as e:
                        console.print(f"[red]Error processing root chunk: {e}[/red]")
                
                if 'first_level_analyzer' in chunk:
                    try:
                        fla_messages = chunk['first_level_analyzer'].get("messages", [])
                        for msg in fla_messages:
                            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                                for tool_call in msg.tool_calls:
                                    console.print(f"[cyan]→ First-Level Analyzer:[/cyan] Calling tool '{tool_call['name']}'...", style="dim")
                    except Exception as e:
                        console.print(f"[red]Error processing first_level_analyzer chunk: {e}[/red]")
                
                if 'sub_agent' in chunk:
                    try:
                        sub_messages = chunk['sub_agent'].get("messages", [])
                        
                        for msg in sub_messages:
                            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                                for tool_call in msg.tool_calls:
                                    console.print(f"[magenta]→ Sub-Agent:[/magenta] Calling tool '{tool_call['name']}'...", style="dim")
                        
                        for msg in reversed(sub_messages):
                            if hasattr(msg, 'content'):
                                sub_message_text = normalize_message_content(msg)
                                if sub_message_text:
                                    last_sub_message_text = sub_message_text
                                    break
                    except Exception as e:
                        console.print(f"[red]Error processing sub_agent chunk: {e}[/red]")

            if last_sub_message_text:
                console.print(
                    Panel(
                        Markdown(last_sub_message_text),
                        title="[bold green]Actionable Result[/bold green]",
                        border_style="green",
                    )
                )
            else:
                console.print("[yellow]No final text response received from agent.[/yellow]")
            
            console.print("")
            import sys
            sys.stdout.flush()
            sys.stderr.flush()
            

        except (KeyboardInterrupt, EOFError):
            print("\nExiting...")
            break

def normalize_message_content(msg):
    if isinstance(msg.content, str):
        if msg.content:
            return msg.content
        else:
            return ""
    elif isinstance(msg.content, list):
        texts = []
        for item in msg.content:
            if isinstance(item, dict):
                if 'text' in item:
                    texts.append(item['text'])
            elif isinstance(item, str):
                texts.append(item)
        return "\n".join(texts)
    return ""


if __name__ == "__main__":
    main()