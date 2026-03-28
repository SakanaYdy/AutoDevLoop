export class Vector2 {
  constructor(public x: number = 0, public y: number = 0) {}

  clone(): Vector2 {
    return new Vector2(this.x, this.y);
  }

  equals(other: Vector2): boolean {
    return this.x === other.x && this.y === other.y;
  }

  dot(other: Vector2): number {
    return this.x * other.x + this.y * other.y;
  }
}