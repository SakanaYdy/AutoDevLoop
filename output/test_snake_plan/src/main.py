import pygame
import sys

# 初始化pygame
pygame.init()

# 屏幕设置
WIDTH, HEIGHT = 800, 600
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption('Snake Game')
clock = pygame.time.Clock()

# 字体
font_large = pygame.font.SysFont(None, 48)

# 游戏状态
running = True
game_over = False
GAME_OVER_DISPLAY_TIME_MS = 2000  # 2秒
game_over_start_time = 0

# 主游戏循环
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        # 其他事件处理（如按键）...

    # 游戏逻辑（示例：假设T8已实现碰撞检测并设置 game_over = True）
    # if collision_happened:
    #     game_over = True
    #     game_over_start_time = pygame.time.get_ticks()

    # 渲染
    screen.fill((0, 0, 0))  # 黑色背景

    if game_over:
        # 渲染 'Game Over' 文本
        text = font_large.render('Game Over', True, (255, 0, 0))
        text_rect = text.get_rect(center=(WIDTH // 2, HEIGHT // 2))
        screen.blit(text, text_rect)

        # 检查是否已显示满2秒
        if pygame.time.get_ticks() - game_over_start_time >= GAME_OVER_DISPLAY_TIME_MS:
            pygame.quit()
            sys.exit(0)
    else:
        # 正常游戏渲染（由T8等任务实现）
        pass

    pygame.display.flip()
    clock.tick(60)

pygame.quit()
sys.exit(0)