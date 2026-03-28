import { GameState } from './game-state';

export function render(ctx: CanvasRenderingContext2D, state: GameState): void {
  // 清屏：填充黑色背景
  ctx.fillStyle = 'black';
  ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);

  if (state.gameOver) {
    // Game Over 状态：仅显示 'Game Over'
    ctx.fillStyle = 'white';
    ctx.font = '48px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('Game Over', ctx.canvas.width / 2, ctx.canvas.height / 2);
  } else {
    // 游戏进行中：不显示任何文本

    // 绘制蛇节：每个为 20×20 绿色矩形
    ctx.fillStyle = 'green';
    for (const segment of state.snake) {
      ctx.fillRect(segment.x, segment.y, 20, 20);
    }

    // 绘制食物：20×20 红色矩形
    ctx.fillStyle = 'red';
    ctx.fillRect(state.food.x, state.food.y, 20, 20);
  }
}