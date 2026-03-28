import { Vector2 } from "./math";

export interface DirectionState {
  current: Vector2;
}

export class InputHandler {
  private direction: DirectionState = { current: new Vector2(0, 0) };
  private lastKeyState = new Map<string, boolean>();

  // 映射 WASD 到方向向量（Y轴向上）
  private readonly keyToDir: Map<string, Vector2> = new Map([
    ['w', new Vector2(0, 1)],
    ['a', new Vector2(-1, 0)],
    ['s', new Vector2(0, -1)],
    ['d', new Vector2(1, 0)],
  ]);

  handleKeyDown(event: KeyboardEvent): void {
    const key = event.key.toLowerCase();
    if (!this.keyToDir.has(key)) return;

    const newDir = this.keyToDir.get(key)!;
    // 禁止180°反向：若新方向与当前方向点积为-1（完全相反），则忽略
    if (this.direction.current.dot(newDir) === -1) return;

    // 忽略无效方向：若新方向与当前方向相同，则不更新
    if (this.direction.current.equals(newDir)) return;

    // 仅在按键首次按下时更新（防重复触发）
    if (this.lastKeyState.get(key) === true) return;

    this.direction.current = newDir;
    this.lastKeyState.set(key, true);
  }

  handleKeyUp(event: KeyboardEvent): void {
    const key = event.key.toLowerCase();
    this.lastKeyState.set(key, false);
  }

  getDirection(): Vector2 {
    return this.direction.current.clone();
  }
}