# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Purpose

Wire Packing Simulator - An engineering optimization tool for calculating optimal arrangement of circular cross-section wires within constrained workspaces to achieve minimum height (maximum packing density). Used for electrical wire bundling, cable management, and industrial packing problems.

## Commands

### Run Main Simulation
```bash
python simulation_claude_v2.py
```

### Run GUI Application
```bash
python wire_packing_gui.py
```

### Run Algorithm Comparison Test
```bash
python compare_algorithms.py
```

### Test Logging Functionality
```bash
python test_logging.py
```

### Install Dependencies
```bash
pip install numpy matplotlib scipy
```

### Create Required Directories
```bash
mkdir log output
```

## Architecture

### Core Components

1. **WirePackingSimulator Class** (in `simulation_claude_v2.py` and `wire_packing_gui.py`)
   - Main simulation engine with **two optimization modes**: standard and adaptive
   - **Logging Integration**: All instances accept optional `logger` parameter
   - **Core Methods**:
     - `optimize(use_adaptive=False)`: Standard differential evolution (single strategy)
     - `optimize_adaptive()`: Advanced optimization with 4 strategies + local search
     - `local_search()`: Gradient descent refinement (for ≤30 wires)
     - `calculate_stable_position()`: Physics-based wire placement (solves for stable y-position given x)
     - `evaluate_configuration()`: Objective function (calculates max height for given x-positions)
     - `visualize(show_plot=True)`: Matplotlib visualization with optional display control
     - `save_configuration()`, `load_configuration()`: JSON-based persistence
   - **Diverse Initial Population Generation**:
     - `generate_physics_based_initial()`: Energy-minimization placement (largest wires first)
     - `generate_hexagonal_initial()`: Hexagonal lattice arrangement
     - `generate_wall_priority_initial()`: Alternating wall placement
     - `generate_center_focused_initial()`: Centered Gaussian distribution
     - `generate_diverse_initial_population()`: Combines all strategies for robust initialization
   - Optimization objective: Minimize maximum wire height with constraints (no overlap, within boundaries)

2. **OptimizedWirePackingSimulator** (`optimized_packing.py`)
   - Advanced implementation with multi-stage optimization for large wire counts (>30 wires)
   - Greedy initialization strategy for better starting positions
   - Enhanced convergence detection and adaptive strategies
   - Use when standard simulator performance is insufficient

3. **Logging System** (`logger_utils.py`)
   - `SimulatorLogger` class provides unified logging across all components
   - **Two log files per session** (timestamped):
     - `log/debug_YYYYMMDD_HHMMSS.log`: All log levels (DEBUG+), includes wire positions, optimization steps
     - `log/error_YYYYMMDD_HHMMSS.log`: Warnings and errors only, includes stack traces
   - Console output for INFO+ messages
   - Specialized methods: `log_simulation_start()`, `log_simulation_end()`, `log_wire_position()`
   - UTF-8 encoding for Japanese text support

4. **GUI Application** (`wire_packing_gui.py`)
   - Tkinter-based interface with integrated logging
   - Features:
     - Real-time wire diameter and count configuration
     - Manual wire positioning with drag-and-drop
     - Threaded optimization (non-blocking UI)
     - Side-by-side initial vs optimized comparison
     - Auto-saves results with timestamps to `output/`
   - Multi-stage optimization automatically enabled for 30+ wires

5. **Configuration and Output System**
   - `wire_10_position.json`: Command-line simulator saved state
   - `wire_position_gui.json`: GUI simulator saved state
   - `output/`: Timestamped results (PNG/JPG images, JSON configurations)
   - `log/`: Debug and error logs (auto-created)

### Key Parameters

- `workspace_width`: Width constraint in mm (typically 0.8-2.3mm)
  - Often multiplied by factors like 1.125 or 1.875 in `__main__` (see line 672)
  - Common presets: 0.5sq → 0.8mm, 0.75sq → 1.1mm, 2.0sq → 1.8mm
- `wire_diameters`: List of wire diameters in mm
  - Common values: 0.3mm (stranded wire), 0.4mm, 1.1mm, 1.8mm
  - Can specify large counts like `[0.3] * 11 * 3` for 33 wires
- `max_iter`: Optimization iterations (default 10000, use 100-1000 for testing)
- `initial_mode`: 'random' or 'previous' (uses saved configuration as starting point)

### Optimization Strategy Selection

The simulator supports **two optimization approaches** that can be switched via the `use_adaptive` parameter:

1. **Standard Optimization** (`use_adaptive='no'`):
   - Single differential evolution strategy (best1bin)
   - Faster execution, suitable for simple cases
   - Good for <30 wires or when speed is critical
   - Population size: 15

2. **Adaptive Optimization** (`use_adaptive='yes'`):
   - Tests 4 DE strategies: best1bin, rand1bin, currenttobest1bin, best2bin
   - Adaptive population size: max(20, min(50, num_wires * 3))
   - Applies local search refinement for ≤30 wires
   - Automatically selects best result across strategies
   - ~4x slower but often finds better solutions

3. **Auto Mode** (`use_adaptive='auto'`, **default**):
   - Automatically chooses based on wire count:
     - ≥30 wires → Adaptive optimization
     - <30 wires → Standard optimization
   - Recommended for most use cases

**How to Switch Methods** (in `simulation_claude_v2.py`):
```python
# Line 1067: Change the use_adaptive parameter
result = run_simulation(
    workspace_width=workspace_width,
    wire_diameters=wire_diameters,
    use_previous_config=use_previous_config,
    initial_mode=initial_mode,
    max_iter=max_iter,
    use_adaptive='auto'  # Change to 'yes', 'no', or 'auto'
)
```

### Simulation Execution Patterns

1. **Command-line execution** (`simulation_claude_v2.py`):
   - Parameters set in `__main__` block (lines 665-685)
   - Current settings (lines 671-677):
     ```python
     workspace_width = 1.1 * 1.875  # 0.75sq with 1.875x multiplier
     wire_diameters = [0.3] * 11 * 3  # 33 stranded wires
     ```
   - Toggle `use_previous_config=True` to load from JSON (line 674)
   - Modify `use_adaptive` on line 1067 to switch optimization strategies
   - Uncomment `run_simulation()` (line 667) for interactive mode

2. **GUI execution** (`wire_packing_gui.py`):
   - All parameters configurable via UI
   - Manual initial positions via drag-and-drop
   - Progress bar during optimization
   - Automatically uses adaptive optimization for 30+ wires
   - Results auto-exported with timestamp

3. **Algorithm comparison** (`compare_algorithms.py`):
   - Benchmarks original vs optimized algorithms
   - Generates performance comparison reports

4. **Logging test** (`test_logging.py`):
   - Validates logging functionality
   - Creates sample logs for inspection
   - Tests error handling and exception logging

### Physics and Optimization Details

- **Stable Position Calculation**: For each wire at x-coordinate, finds minimum y that satisfies:
  - Ground contact: `y >= radius`
  - No overlap with existing wires: distance > sum of radii
  - Algorithm iterates through placed wires to find highest contact point

- **Standard Differential Evolution Configuration**:
  - Population size: 15
  - Strategy: 'best1bin'
  - Mutation: (0.5, 1)
  - Recombination: 0.7
  - Bounds: `[radius, workspace_width - radius]` for each wire's x-position
  - Seed: 42 for reproducibility
  - Workers: -1 (parallel) in GUI version

- **Adaptive Differential Evolution** (`optimize_adaptive` method):
  - **Population Sizing**: `max(20, min(50, num_wires * 3))` - scales with problem complexity
  - **Strategy Testing**: Evaluates all 4 strategies in sequence:
    1. `best1bin`: mutation=(0.5,1), recombination=0.7 (exploration-focused)
    2. `rand1bin`: mutation=(0.5,1), recombination=0.7 (diversity-focused)
    3. `currenttobest1bin`: mutation=(0.5,1), recombination=0.9 (exploitation-focused)
    4. `best2bin`: mutation=(0.3,0.8), recombination=0.7 (balanced approach)
  - **Initial Population**: Uses `generate_diverse_initial_population()` for robust starting points
  - **Local Search Refinement**: Applied to best result if ≤30 wires
    - Gradient descent with numerical differentiation
    - Learning rate: 0.01 with decay (0.95 per iteration)
    - Max iterations: 100
    - Boundary-constrained updates

- **Diverse Initial Population Generation**:
  - Physics-based: Energy minimization, largest wires placed first
  - Hexagonal: Lattice-based regular arrangement
  - Wall-priority: Alternating left/right wall placement
  - Center-focused: Gaussian distribution around center
  - Random perturbations: 25% of population with noise-injected variants
  - Combines all approaches to avoid local minima

- **Performance Characteristics**:
  - Standard optimization: ~30-60s for 33 wires @ 2000 iterations
  - Adaptive optimization: ~120-240s for 33 wires @ 2000 iterations (4 strategies)
  - Local search: +10-20s overhead for ≤30 wires
  - Typical improvement: 5-15% better packing density with adaptive mode

### Logging Integration Points

When modifying code, preserve logging calls:
- Initialize simulator with logger: `WirePackingSimulator(..., logger=get_logger())`
- Wrap file I/O in try/except with `logger.error(..., exc_info=True)`
- Log optimization start/end with `log_simulation_start()` / `log_simulation_end()`
- Major state changes should call `logger.info()`

### Platform-specific Configuration

- Windows: MS Gothic, Yu Gothic, Meiryo fonts
- macOS: Hiragino Sans, Hiragino Kaku Gothic Pro fonts
- Linux: Noto Sans CJK JP, IPAexGothic, IPAPGothic fonts
- Virtual environments: `.venv/` (Windows), `.venv_mac/` (macOS)

## Dependencies

- **numpy**: Array operations, random initialization
- **matplotlib**: Visualization, Japanese font rendering
- **scipy**: `differential_evolution` optimizer, spatial utilities
- **tkinter**: GUI framework (Python standard library)
- **Python 3.12.5** recommended

## Best Practices

### Optimization Strategy Selection

- **Use standard optimization** when:
  - Wire count < 30
  - Speed is more important than optimal density
  - Quick iterative testing
  - Workspace is relatively unconstrained

- **Use adaptive optimization** when:
  - Wire count ≥ 30
  - Maximum packing density is critical
  - Production/final results needed
  - Willing to wait 2-4x longer for better results

- **Use auto mode** (default) for:
  - General-purpose usage
  - Automated workflows
  - Batch processing with varying wire counts

### Parameter Tuning

- **max_iter recommendations**:
  - Testing/development: 100-500 iterations
  - Standard runs: 1000-2000 iterations
  - High-precision: 5000-10000 iterations
  - Diminishing returns beyond 10000

- **workspace_width multipliers**:
  - 1.0x: Theoretical minimum (often infeasible)
  - 1.125x: Tight packing, may fail for complex arrangements
  - 1.5x: Balanced approach
  - 1.875x: Conservative, usually successful
  - 2.0x+: Very conservative, quick convergence

### Logging and Debugging

- **Check logs after failures**:
  ```bash
  # View recent errors
  cat log/error_*.log | tail -50

  # View full debug trace
  cat log/debug_*.log | grep ERROR
  ```

- **Reduce log file size**:
  - Wire position logging is commented out by default (line 345-346)
  - Avoid DEBUG level in production
  - Periodically clean old logs from `log/` directory

- **Monitor optimization progress**:
  - Console shows strategy progress in adaptive mode
  - Debug logs contain iteration-by-iteration details
  - GUI shows real-time progress bar

### Common Issues

1. **Optimization fails to find valid configuration**:
   - Increase `workspace_width` multiplier
   - Reduce wire count or diameters
   - Try adaptive optimization for better exploration
   - Check if wires physically fit (sum of diameters < workspace_width * 2)

2. **Execution too slow**:
   - Reduce `max_iter` for testing
   - Use standard optimization instead of adaptive
   - Reduce wire count for initial testing
   - Check for background processes consuming CPU

3. **Visualization not showing**:
   - Set `show_plot=True` in `visualize()` call
   - Check if running in headless environment
   - Verify matplotlib backend configuration

4. **Large log files**:
   - Ensure wire position logging is commented out (lines 345-346)
   - Clean old logs periodically
   - Consider implementing log rotation

## File References

- **Main simulator**: `simulation_claude_v2.py`
  - Line 1067: Optimization strategy selection
  - Lines 671-677: Main configuration parameters
  - Lines 67-262: Diverse initial population methods
  - Lines 360-421: Local search implementation
  - Lines 423-511: Adaptive optimization implementation

- **Logging system**: `logger_utils.py`
  - Full documentation in `LOGGING_README.md`

- **GUI application**: `wire_packing_gui.py`
  - Automatically enables adaptive optimization for 30+ wires

- **Configuration files**:
  - `wire_10_position.json`: Command-line results
  - `wire_position_gui.json`: GUI results
  - Output images: `output/initial_config_*.jpg`, `output/optimized_config_*.jpg`