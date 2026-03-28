export class Food {
  private position: [number, number];
  private gridSize: number;
  private snakeBody: Set<string>; // 使用字符串化坐标如 'x,y' 提升查找效率

  constructor(gridSize: number, initialSnakeBody: [number, number][]) {
    this.gridSize = gridSize;
    this.snakeBody = new Set(initialSnakeBody.map(([x, y]) => `${x},${y}`));
    this.position = this.generateNewPosition();
  }

  get pos(): [number, number] {
    return this.position;
  }

  /** 生成不在蛇身内的随机合法坐标 */
  private generateNewPosition(): [number, number] {
    const candidates = new Set<string>();
    // 构建所有网格点（优化：仅在必要时全量生成；实际中可采样重试）
    // 此处采用安全重试策略，避免内存爆炸，适用于合理gridSize（如30x30）
    const maxAttempts = this.gridSize * this.gridSize;
    for (let i = 0; i < maxAttempts; i++) {
      const x = Math.floor(Math.random() * this.gridSize);
      const y = Math.floor(Math.random() * this.gridSize);
      const key = `${x},${y}`;
      if (!this.snakeBody.has(key)) {
        return [x, y];
      }
    }
    throw new Error('No valid food position available: grid fully occupied by snake');
  }

  /** 通知蛇身更新后重新生成食物 */
  respawn(snakeBody: [number, number][]): void {
    this.snakeBody = new Set(snakeBody.map(([x, y]) => `${x},${y}`));
    this.position = this.generateNewPosition();
  }
}