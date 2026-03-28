import pygame
import sys

from src.snake import Snake
from src.board import Board


def main():
    pygame.init()
    screen = pygame.display.set_mode((800, 600))
    pygame.display.set_caption("Snake Game")
    clock = pygame.time.Clock()
    
    board = Board(width=80, height=60)  # 单位：格
    snake = Snake(initial_x=40, initial_y=30)
    
    # 固定逻辑更新间隔：100ms → 10次/秒
    MOVE_INTERVAL_MS = 100
    last_move_time = pygame.time.get_ticks()
    
    running = True
    while running:
        current_time = pygame.time.get_ticks()
        
        # 处理事件
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_UP:
                    snake.change_direction(0, -1)
                elif event.key == pygame.K_DOWN:
                    snake.change_direction(0, 1)
                elif event.key == pygame.K_LEFT:
                    snake.change_direction(-1, 0)
                elif event.key == pygame.K_RIGHT:
                    snake.change_direction(1, 0)
        
        # 按真实时间触发移动（delta-time based, fixed step）
        if current_time - last_move_time >= MOVE_INTERVAL_MS:
            snake.move()
            last_move_time = current_time
        
        # 渲染（不限速）
        screen.fill((0, 0, 0))
        board.draw(screen)
        snake.draw(screen)
        pygame.display.flip()
        
        # 保持时钟稳定（不影响逻辑，仅限渲染节流与统计）
        clock.tick(60)  # 最大60 FPS，但逻辑完全独立
    
    pygame.quit()
    sys.exit()

if __name__ == "__main__":
    main()