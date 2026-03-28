export function updateGame(snake: number[][], foodPos: number[], gridSize: number): { snake: number[][]; foodPos: number[]; score: number } {
  const head = [...snake[0]];
  let newSnake = [...snake];
  let newFoodPos = [...foodPos];
  let score = 0;

  // 假设调用前已更新 head（如根据方向移动），此处仅处理碰撞与增长
  if (head[0] === foodPos[0] && head[1] === foodPos[1]) {
    score = 1; // 或累加，按上下文应为全局 score 累加，此处返回增量便于上层聚合
    // 不弹出尾节 → 蛇自然增长
    newSnake = [head, ...snake]; // 头部插入，长度+1

    // 在剩余空闲网格中生成新 foodPos，确保不与新蛇身重叠
    const occupied = new Set<string>();
    for (const seg of newSnake) {
      occupied.add(`${seg[0]},${seg[1]}`);
    }

    let attempts = 0;
    const maxAttempts = gridSize * gridSize;
    do {
      newFoodPos = [
        Math.floor(Math.random() * gridSize),
        Math.floor(Math.random() * gridSize)
      ];
      attempts++;
    } while (
      occupied.has(`${newFoodPos[0]},${newFoodPos[1]}`) && 
      attempts < maxAttempts
    );
  }

  return { snake: newSnake, foodPos: newFoodPos, score };
}