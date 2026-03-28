/**
 * 网格系统定义与坐标映射工具
 * - 单元大小：20×20 像素
 * - 游戏区域：40 列（x: 0–39） × 30 行（y: 0–29）
 * - 屏幕原点在左上角，y轴向下为正
 */

export const GRID_CELL_WIDTH = 20;
export const GRID_CELL_HEIGHT = 20;

export const GRID_COLS = 40; // x in [0, 39]
export const GRID_ROWS = 30; // y in [0, 29]

/**
 * 将屏幕像素坐标 (pxX, pxY) 映射为网格坐标 (gridX, gridY)
 * 截断取整，确保结果在有效网格范围内 [0, cols-1] × [0, rows-1]
 */
export function pixelToGrid(pxX: number, pxY: number): { x: number; y: number } {
  const gridX = Math.max(0, Math.min(GRID_COLS - 1, Math.floor(pxX / GRID_CELL_WIDTH)));
  const gridY = Math.max(0, Math.min(GRID_ROWS - 1, Math.floor(pxY / GRID_CELL_HEIGHT)));
  return { x: gridX, y: gridY };
}

/**
 * 将网格坐标 (gridX, gridY) 映射为屏幕像素坐标（返回单元左上角像素位置）
 */
export function gridToPixel(gridX: number, gridY: number): { x: number; y: number } {
  return {
    x: gridX * GRID_CELL_WIDTH,
    y: gridY * GRID_CELL_HEIGHT
  };
}