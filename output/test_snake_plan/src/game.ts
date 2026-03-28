import { Snake, Direction, Position } from './snake';
import { Food } from './food';

export class Game {
  snake: Snake;
  food: Food;
  game_over: boolean = false;
  width: number = 40;
  height: number = 30;

  constructor() {
    this.snake = new Snake();
    this.food = new Food();
  }

  update(): void {
    if (this.game_over) return;

    // Move snake
    this.snake.move();

    // Check collision: wall or self
    const head = this.snake.body[0];
    
    // 1. Check boundary: x < 0, x >= width, y < 0, y >= height
    if (
      head.x < 0 || 
      head.x >= this.width || 
      head.y < 0 || 
      head.y >= this.height
    ) {
      this.game_over = true;
      return;
    }

    // 2. Check self-collision: head collides with any segment from index 1 to end (exclude tail, but note: tail may be same as head only after move if length=1; safe to check [1..length-1])
    for (let i = 1; i < this.snake.body.length; i++) {
      if (head.x === this.snake.body[i].x && head.y === this.snake.body[i].y) {
        this.game_over = true;
        return;
      }
    }
  }

  render(ctx: CanvasRenderingContext2D): void {
    this.snake.render(ctx);
    this.food.render(ctx);
  }
}