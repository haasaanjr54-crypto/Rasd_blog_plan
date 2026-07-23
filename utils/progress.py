# utils/progress.py
# Rich-based animated progress display for the blog pipeline.
#
# Features:
#   - Animated progress bar with spinner
#   - Real-time stats (elapsed time, LLM calls, words, steps)
#   - Step-by-step status with checkmarks/spinners
#   - Color-coded output
#   - Publish status indicator

import time
from dataclasses import dataclass, field
from typing import Optional

from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.progress import (
    Progress,
    SpinnerColumn,
    BarColumn,
    TextColumn,
    TimeElapsedColumn,
    MofNCompleteColumn,
)
from rich.layout import Layout
from rich.align import Align


console = Console()

# Step definitions with icons and display names
PIPELINE_STEPS = [
    ("research",    "Researching topic",     "🔍"),
    ("outline",     "Generating outline",    "📋"),
    ("blog",        "Writing content",       "✍️"),
    ("seo",         "SEO metadata",          "🎯"),
    ("translate",   "Translating to Arabic", "🌐"),
    ("image",       "Fetching image",        "🖼️"),
    ("save",        "Saving blog",           "💾"),
    ("publish",     "Publishing to web",     "🚀"),
]

STEP_ICONS = {
    "pending":   ("⏳", "dim"),
    "active":    ("⚡", "bold cyan"),
    "completed": ("✅", "bold green"),
    "failed":    ("❌", "bold red"),
}


@dataclass
class StepState:
    """Tracks the state of a pipeline step."""
    name: str
    display_name: str
    icon: str
    status: str = "pending"  # pending, active, completed, failed
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    error: Optional[str] = None

    @property
    def duration(self) -> float:
        if self.start_time is None:
            return 0.0
        end = self.end_time or time.time()
        return end - self.start_time


@dataclass
class PipelineStats:
    """Real-time pipeline statistics."""
    total_steps: int = 8
    current_step: int = 0
    llm_calls: int = 0
    words_generated: int = 0
    blog_id: str = ""
    topic_title: str = ""
    start_time: float = field(default_factory=time.time)
    publish_status: str = "pending"  # pending, success, failed, skipped

    @property
    def elapsed(self) -> float:
        return time.time() - self.start_time

    @property
    def progress_pct(self) -> float:
        return (self.current_step / self.total_steps) * 100


class PipelineProgress:
    """
    Rich-based animated progress display for the blog pipeline.

    Usage:
        progress = PipelineProgress("001", "AI Agents Guide")
        with progress:
            progress.start_step("research")
            # ... do work ...
            progress.end_step("research")
            progress.update(llm_calls=1)
    """

    def __init__(self, blog_id: str = "", topic_title: str = ""):
        self.stats = PipelineStats(
            blog_id=blog_id,
            topic_title=topic_title[:60],
        )
        self.steps = [
            StepState(name, display, icon)
            for name, display, icon in PIPELINE_STEPS
        ]
        self._live: Optional[Live] = None
        self._progress: Optional[Progress] = None
        self._task_id = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *args):
        self.stop()

    def start(self):
        """Start the live display."""
        self.stats.start_time = time.time()

        self._progress = Progress(
            SpinnerColumn("dots", style="bold cyan"),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(
                bar_width=40,
                complete_style="bold green",
                finished_style="bold green",
                pulse_style="bold cyan",
            ),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=console,
            transient=False,
        )

        self._task_id = self._progress.add_task(
            "Processing...",
            total=self.stats.total_steps,
            completed=0,
        )

        self._live = Live(
            self._build_layout(),
            console=console,
            refresh_per_second=12,
            transient=False,
        )
        self._live.start()

    def stop(self):
        """Stop the live display."""
        if self._live:
            self._live.stop()
            self._live = None

    def start_step(self, step_name: str):
        """Mark a step as active."""
        for step in self.steps:
            if step.name == step_name:
                step.status = "active"
                step.start_time = time.time()
                break

        self.stats.current_step = sum(
            1 for s in self.steps if s.status in ("completed", "failed")
        )
        self._refresh()

    def end_step(self, step_name: str, success: bool = True, error: str = ""):
        """Mark a step as completed or failed."""
        for step in self.steps:
            if step.name == step_name:
                step.status = "completed" if success else "failed"
                step.end_time = time.time()
                step.error = error
                break

        self.stats.current_step = sum(
            1 for s in self.steps if s.status in ("completed", "failed")
        )

        if self._progress and self._task_id is not None:
            self._progress.update(
                self._task_id,
                completed=self.stats.current_step,
                description=self._get_step_description(),
            )

        self._refresh()

    def update(self, llm_calls: int = 0, words: int = 0):
        """Update running stats."""
        if llm_calls:
            self.stats.llm_calls = llm_calls
        if words:
            self.stats.words_generated = words
        self._refresh()

    def set_publish_status(self, status: str):
        """Set publish result status."""
        self.stats.publish_status = status
        self._refresh()

    def _get_step_description(self) -> str:
        """Get description for the progress bar."""
        for step in self.steps:
            if step.status == "active":
                return f"{step.icon} {step.display_name}..."
        completed = sum(1 for s in self.steps if s.status == "completed")
        if completed == len(self.steps):
            return "✅ Complete!"
        return "Processing..."

    def _build_layout(self) -> Layout:
        """Build the full layout with header, steps, stats, and progress."""
        layout = Layout()

        header = self._build_header()
        steps_table = self._build_steps_table()
        stats_table = self._build_stats_table()
        progress_bar = self._build_progress_bar()

        layout.split_column(
            Layout(header, size=3),
            Layout(name="body"),
        )

        layout["body"].split_column(
            Layout(steps_table, size=len(self.steps) + 2),
            Layout(stats_table, size=5),
            Layout(progress_bar, size=3),
        )

        return layout

    def _build_header(self) -> Panel:
        """Build the header panel."""
        title = Text()
        title.append("  BLOG PLANNER AGENT", style="bold white")
        title.append("  │  ", style="dim")
        title.append(f"Blog #{self.stats.blog_id}", style="bold cyan")

        topic = Text()
        topic.append(f"  {self.stats.topic_title}", style="italic dim")

        return Panel(
            Align.left(title),
            subtitle=topic,
            border_style="bold blue",
            padding=(0, 1),
        )

    def _build_steps_table(self) -> Table:
        """Build the steps status table."""
        table = Table(
            show_header=True,
            header_style="bold",
            border_style="dim",
            expand=True,
            padding=(0, 1),
        )
        table.add_column("Step", width=3)
        table.add_column("Status", width=12)
        table.add_column("Task", min_width=25)
        table.add_column("Time", width=10, justify="right")

        for step in self.steps:
            icon, style = STEP_ICONS.get(step.status, ("❓", "dim"))

            # Status text
            status_map = {
                "pending":   Text("Pending", style="dim"),
                "active":    Text("Running", style="bold cyan"),
                "completed": Text("Done", style="bold green"),
                "failed":    Text("Failed", style="bold red"),
            }
            status_text = status_map.get(step.status, Text(step.status))

            # Duration
            if step.duration > 0:
                dur = f"{step.duration:.1f}s"
            elif step.status == "active":
                dur = "..."
            else:
                dur = "—"

            table.add_row(
                f"[{style}]{icon}[/{style}]",
                status_text,
                step.display_name,
                dur,
            )

        return table

    def _build_stats_table(self) -> Table:
        """Build the stats panel."""
        table = Table(
            show_header=False,
            box=None,
            expand=True,
            padding=(0, 2),
        )
        table.add_column("Label", style="dim")
        table.add_column("Value", style="bold")

        elapsed = self.stats.elapsed
        mins = int(elapsed // 60)
        secs = int(elapsed % 60)
        time_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"

        table.add_row("⏱️  Elapsed", time_str)
        table.add_row("🧠 LLM Calls", str(self.stats.llm_calls))
        table.add_row("📝 Words", f"{self.stats.words_generated:,}")
        table.add_row("📊 Progress", f"{self.stats.progress_pct:.0f}%")

        # Publish status
        pub_map = {
            "pending":  Text("Waiting", style="dim"),
            "success":  Text("Published ✓", style="bold green"),
            "failed":   Text("Failed ✗", style="bold red"),
            "skipped":  Text("Skipped", style="dim yellow"),
        }
        pub_text = pub_map.get(self.stats.publish_status, Text(self.stats.publish_status))
        table.add_row("🚀 Publish", pub_text)

        return Panel(table, title="[bold]Stats[/bold]", border_style="cyan", expand=True)

    def _build_progress_bar(self) -> Panel:
        """Build the progress bar panel."""
        if self._progress:
            return Panel(
                self._progress,
                border_style="green",
                expand=True,
            )
        return Panel("Initializing...", border_style="dim", expand=True)

    def _refresh(self):
        """Refresh the live display."""
        if self._live:
            self._live.update(self._build_layout())


def print_summary_table(results: list):
    """Print a final summary table of all blog results."""
    from rich.table import Table as RichTable
    from rich.panel import Panel as RichPanel

    table = RichTable(
        title="Blog Generation Results",
        show_header=True,
        header_style="bold cyan",
        border_style="blue",
        expand=True,
    )
    table.add_column("#", width=4)
    table.add_column("Blog ID", width=8)
    table.add_column("Status", width=10)
    table.add_column("Time", width=10, justify="right")
    table.add_column("LLM", width=6, justify="right")
    table.add_column("Words", width=8, justify="right")
    table.add_column("Publish", width=12)
    table.add_column("Path", min_width=20)

    for i, r in enumerate(results, 1):
        status = Text("✅", style="bold green") if r.success else Text("❌", style="bold red")

        mins = int(r.total_time_seconds // 60)
        secs = int(r.total_time_seconds % 60)
        time_str = f"{mins}m{secs:02d}s" if mins > 0 else f"{secs}s"

        words = r.steps_completed.count("blog")  # rough indicator
        pub = Text("Published", style="bold green") if r.published_to_backend else Text("Local only", style="dim")

        path = str(r.blog_path.name) if r.blog_path else "—"

        table.add_row(
            str(i),
            r.blog_id or "—",
            status,
            time_str,
            str(r.llm_calls),
            f"{r.backend_post_id or '—'}",
            pub,
            path,
        )

    # Overall stats
    total_time = sum(r.total_time_seconds for r in results)
    total_llm = sum(r.llm_calls for r in results)
    successes = sum(1 for r in results if r.success)
    published = sum(1 for r in results if r.published_to_backend)

    mins = int(total_time // 60)
    secs = int(total_time % 60)
    time_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"

    summary = Text()
    summary.append(f"\n  Total: ", style="bold")
    summary.append(f"{len(results)} blogs  │  ", style="white")
    summary.append(f"{successes} succeeded  │  ", style="green")
    summary.append(f"{published} published  │  ", style="cyan")
    summary.append(f"{total_llm} LLM calls  │  ", style="yellow")
    summary.append(f"{time_str} total", style="white")

    console.print()
    console.print(table)
    console.print(Panel(summary, border_style="green", expand=True))
    console.print()
