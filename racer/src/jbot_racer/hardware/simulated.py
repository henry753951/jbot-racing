class SimulatedMotors:
    """Motors that only remember the last duty, for laptops and tests."""

    def __init__(self) -> None:
        self.left = 0.0
        self.right = 0.0

    def set_duty(self, left: float, right: float) -> None:
        for duty in (left, right):
            if not -1.0 <= duty <= 1.0:
                raise ValueError(f"duty {duty} is outside [-1, 1]")
        self.left = left
        self.right = right

    def stop(self) -> None:
        self.left = 0.0
        self.right = 0.0
