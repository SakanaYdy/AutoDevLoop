export interface SnakeState {
  body: [number, number][];
  dx: number;
  dy: number;
}

export const initialSnakeState: SnakeState = {
  body: [
    [20, 15],
    [19, 15],
    [18, 15]
  ],
  dx: 1,
  dy: 0
};