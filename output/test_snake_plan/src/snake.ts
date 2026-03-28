export class Snake {
  body: [number, number][]; // [x, y], head at index 0
  direction: 'UP' | 'DOWN' | 'LEFT' | 'RIGHT';

  constructor(head: [number, number]) {
    this.body = [head];
    this.direction = 'RIGHT';
  }

  move(grow: boolean = false): void {
    const [headX, headY] = this.body[0];
    let newHead: [number, number];

    switch (this.direction) {
      case 'UP':
        newHead = [headX, headY - 1];
        break;
      case 'DOWN':
        newHead = [headX, headY + 1];
        break;
      case 'LEFT':
        newHead = [headX - 1, headY];
        break;
      case 'RIGHT':
        newHead = [headX + 1, headY];
        break;
      default:
        throw new Error('Invalid direction');
    }

    // Ensure coordinates remain integer grid points (they are by construction)
    this.body.unshift(newHead);
    if (!grow) {
      this.body.pop();
    }
  }

  setDirection(newDir: 'UP' | 'DOWN' | 'LEFT' | 'RIGHT'): void {
    // Prevent 180-degree reversal
    if (
      (this.direction === 'UP' && newDir === 'DOWN') ||
      (this.direction === 'DOWN' && newDir === 'UP') ||
      (this.direction === 'LEFT' && newDir === 'RIGHT') ||
      (this.direction === 'RIGHT' && newDir === 'LEFT')
    ) {
      return;
    }
    this.direction = newDir;
  }
}