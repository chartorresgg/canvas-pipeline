"""
Progress tracking utilities for course upload operations.
Handles progress display and status tracking.
"""

import time
from typing import Optional, Callable
from colorama import Fore, Style


class ProgressTracker:
    """Utility class for tracking and displaying progress."""
    
    def __init__(self, total_steps: int = 0):
        """Initialize progress tracker."""
        self.total_steps = total_steps
        self.current_step = 0
        self.start_time = None
        self.step_times = []
    
    def start(self) -> None:
        """Start progress tracking."""
        self.start_time = time.time()
        print(Fore.CYAN + "🚀 Iniciando proceso...")
    
    def step(self, message: str, show_progress: bool = True) -> None:
        """Increment step and display progress."""
        self.current_step += 1
        current_time = time.time()
        
        if self.start_time:
            elapsed = current_time - self.start_time
            self.step_times.append(elapsed)
        
        if show_progress and self.total_steps > 0:
            percentage = (self.current_step / self.total_steps) * 100
            progress_bar = self._create_progress_bar(percentage)
            print(f"{Fore.GREEN}✅ {message} {progress_bar} ({self.current_step}/{self.total_steps})")
        else:
            print(f"{Fore.GREEN}✅ {message}")
    
    def error(self, message: str) -> None:
        """Display error message."""
        print(f"{Fore.RED}❌ {message}")
    
    def warning(self, message: str) -> None:
        """Display warning message."""
        print(f"{Fore.YELLOW}⚠️  {message}")
    
    def info(self, message: str) -> None:
        """Display info message."""
        print(f"{Fore.BLUE}ℹ️  {message}")
    
    def success(self, message: str) -> None:
        """Display success message."""
        print(f"{Fore.GREEN}🎉 {message}")
    
    def finish(self, message: str = "Proceso completado") -> None:
        """Finish progress tracking."""
        if self.start_time:
            total_time = time.time() - self.start_time
            print(f"{Fore.GREEN}🎉 {message} (Tiempo total: {total_time:.2f}s)")
        else:
            print(f"{Fore.GREEN}🎉 {message}")
    
    def _create_progress_bar(self, percentage: float, width: int = 20) -> str:
        """Create a visual progress bar."""
        filled = int(width * percentage / 100)
        bar = "█" * filled + "░" * (width - filled)
        return f"[{bar}] {percentage:.1f}%"
    
    def track_operation(self, operation_name: str, operation_func: Callable, *args, **kwargs):
        """Track a specific operation with timing."""
        print(f"{Fore.YELLOW}⏳ {operation_name}...")
        start_time = time.time()
        
        try:
            result = operation_func(*args, **kwargs)
            elapsed = time.time() - start_time
            print(f"{Fore.GREEN}✅ {operation_name} completado ({elapsed:.2f}s)")
            return result
        except Exception as e:
            elapsed = time.time() - start_time
            print(f"{Fore.RED}❌ {operation_name} falló después de {elapsed:.2f}s: {e}")
            raise


class StepTracker:
    """Simple step tracker for operations."""
    
    def __init__(self, total_steps: int):
        """Initialize step tracker."""
        self.total_steps = total_steps
        self.current_step = 0
    
    def next(self, message: str) -> None:
        """Move to next step."""
        self.current_step += 1
        print(f"{Fore.CYAN}[{self.current_step}/{self.total_steps}] {message}")
    
    def get_progress(self) -> float:
        """Get current progress as percentage."""
        return (self.current_step / self.total_steps) * 100 if self.total_steps > 0 else 0


class TimeTracker:
    """Track time for specific operations."""
    
    def __init__(self):
        """Initialize time tracker."""
        self.operations = {}
    
    def start_operation(self, operation_name: str) -> None:
        """Start timing an operation."""
        self.operations[operation_name] = time.time()
    
    def end_operation(self, operation_name: str) -> float:
        """End timing an operation and return elapsed time."""
        if operation_name in self.operations:
            elapsed = time.time() - self.operations[operation_name]
            print(f"{Fore.GREEN}⏱️  {operation_name}: {elapsed:.2f}s")
            del self.operations[operation_name]
            return elapsed
        return 0.0
    
    def get_operation_time(self, operation_name: str) -> Optional[float]:
        """Get elapsed time for an operation without ending it."""
        if operation_name in self.operations:
            return time.time() - self.operations[operation_name]
        return None
