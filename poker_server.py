#!/usr/bin/env python3
"""
德州扑克游戏 - WebSocket 服务器
支持多人实时联机游戏
"""

import asyncio
import json
import random
import uuid
from datetime import datetime
from websockets.asyncio.server import serve

# 游戏常量
SUITS = ['♠', '♥', '♦', '♣']
RANKS = ['2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A']
HAND_RANKS = ['高牌', '一对', '两对', '三条', '顺子', '同花', '葫芦', '四条', '同花顺', '皇家同花顺']

# 玩家座位
PLAYER_SEATS = [
    {'left': '50%', 'top': '8%'},   # 0: 顶部
    {'left': '80%', 'top': '30%'},  # 1: 右上
    {'left': '80%', 'top': '70%'},  # 2: 右下
    {'left': '50%', 'top': '92%'},  # 3: 底部
    {'left': '20%', 'top': '70%'},  # 4: 左下
    {'left': '20%', 'top': '30%'},  # 5: 左上
    {'left': '35%', 'top': '15%'},  # 6
    {'left': '65%', 'top': '15%'},  # 7
    {'left': '65%', 'top': '85%'},  # 8
    {'left': '35%', 'top': '85%'},  # 9
]

class PokerGame:
    def __init__(self, room_id):
        self.room_id = room_id
        self.players = {}  # {player_id: {name, chips, is_host, seat}}
        self.game_state = {
            'players': [],  # list of player dicts
            'community_cards': [],
            'pot': 0,
            'current_bet': 0,
            'dealer_position': 0,
            'current_player': 0,
            'phase': 'waiting',  # waiting, preflop, flop, turn, river, showdown
            'game_round': 0,
            'small_blind': 10,
            'big_blind': 20,
            'player_bets': {},
            'can_check': False,
            'game_started': False
        }
        self.deck = []
        self.current_player_id = None
        
    def create_deck(self):
        deck = []
        for suit in SUITS:
            for rank in RANKS:
                deck.append({'suit': suit, 'rank': rank, 'value': RANKS.index(rank) + 2})
        random.shuffle(deck)
        return deck

    def assign_seat(self, player_id):
        used_seats = {p.get('seat', -1) for p in self.players.values()}
        for i, seat in enumerate(PLAYER_SEATS):
            if i not in used_seats:
                return i
        return len(self.players) % len(PLAYER_SEATS)

    def add_player(self, player_id, name, is_host=False):
        seat = self.assign_seat(player_id)
        self.players[player_id] = {
            'id': player_id,
            'name': name,
            'chips': 1000,
            'is_host': is_host,
            'seat': seat,
            'cards': [],
            'bet': 0,
            'folded': False,
            'allin': False,
            'is_human': True
        }
        return seat

    def remove_player(self, player_id):
        if player_id in self.players:
            del self.players[player_id]
            return True
        return False

    def get_state(self, player_id=None):
        """获取游戏状态，可选择隐藏某些信息"""
        state = {
            'room_id': self.room_id,
            'players': [],
            'community_cards': self.game_state['community_cards'],
            'pot': self.game_state['pot'],
            'current_bet': self.game_state['current_bet'],
            'dealer_position': self.game_state['dealer_position'],
            'current_player': self.game_state['current_player'],
            'phase': self.game_state['phase'],
            'game_round': self.game_state['game_round'],
            'small_blind': self.game_state['small_blind'],
            'big_blind': self.game_state['big_blind'],
            'game_started': self.game_state['game_started'],
            'can_check': self.game_state['can_check']
        }
        
        for pid, p in self.players.items():
            player_info = {
                'id': pid,
                'name': p['name'],
                'chips': p['chips'],
                'seat': p['seat'],
                'bet': p['bet'],
                'folded': p['folded'],
                'allin': p['allin'],
                'is_me': pid == player_id
            }
            # 如果是当前玩家或游戏结束，显示手牌
            if player_id and (pid == player_id or self.game_state['phase'] == 'showdown'):
                player_info['cards'] = p.get('cards', [])
            else:
                # 隐藏其他玩家的手牌
                player_info['cards'] = [{'suit': '?', 'rank': '?'}] * len(p.get('cards', [])) if p.get('cards') else []
            
            state['players'].append(player_info)
        
        # 按座位排序
        state['players'].sort(key=lambda x: x['seat'])
        return state

    def start_game(self):
        if len(self.players) < 2:
            return False, "需要至少2名玩家"
        if len(self.players) > 9:
            return False, "最多9名玩家"
        
        self.game_state['game_started'] = True
        self.game_state['game_round'] = 1
        self.game_state['phase'] = 'preflop'
        return True, "游戏开始"

    def next_round(self):
        """开始新的一局"""
        self.deck = self.create_deck()
        self.game_state['community_cards'] = []
        self.game_state['pot'] = 0
        self.game_state['current_bet'] = 0
        self.game_state['phase'] = 'preflop'
        self.game_state['game_round'] += 1
        
        for p in self.players.values():
            p['cards'] = []
            p['bet'] = 0
            p['folded'] = False
            p['allin'] = False
        
        # 庄家位置
        self.game_state['dealer_position'] = (self.game_state['dealer_position'] + 1) % len(self.players)
        
        # 发牌
        active_players = list(self.players.values())
        for i in range(2):
            for p in active_players:
                if p['chips'] > 0 or p['bet'] > 0:
                    p['cards'].append(self.deck.pop())
        
        # 盲注
        dealer_idx = self.game_state['dealer_position']
        sb_idx = (dealer_idx + 1) % len(active_players)
        bb_idx = (dealer_idx + 2) % len(active_players)
        
        sb_player = active_players[sb_idx]
        bb_player = active_players[bb_idx]
        
        sb_amount = min(self.game_state['small_blind'], sb_player['chips'])
        bb_amount = min(self.game_state['big_blind'], bb_player['chips'])
        
        sb_player['chips'] -= sb_amount
        sb_player['bet'] = sb_amount
        bb_player['chips'] -= bb_amount
        bb_player['bet'] = bb_amount
        
        self.game_state['pot'] = sb_amount + bb_amount
        self.game_state['current_bet'] = bb_amount
        
        # 第一个行动的玩家
        self.game_state['current_player'] = (dealer_idx + 3) % len(active_players)
        
        # 更新座位上的玩家索引
        player_list = list(self.players.values())
        self.game_state['current_player'] = player_list.index(
            player_list[self.game_state['current_player']]
        ) if self.game_state['current_player'] < len(player_list) else 0
        
        return True, "新的一局开始"

# 全局房间管理
rooms = {}
player_rooms = {}  # {player_id: room_id}

def get_or_create_room(host_id, room_code=None):
    """获取或创建房间"""
    if room_code and room_code in rooms:
        return rooms[room_code]
    
    # 创建新房间
    room_id = room_code or str(uuid.uuid4())[:8].upper()
    rooms[room_id] = PokerGame(room_id)
    return rooms[room_id]

def get_room_by_player(player_id):
    """根据玩家ID获取房间"""
    return player_rooms.get(player_id)

def broadcast_to_room(room_id, message, exclude=None):
    """向房间内所有玩家广播消息"""
    if room_id not in rooms:
        return
    room = rooms[room_id]
    for player_id in list(room.players.keys()):
        if player_id != exclude and player_id in connections:
            asyncio.create_task(connections[player_id].send(json.dumps(message)))

# WebSocket 连接管理
connections = {}  # {player_id: websocket}

async def handle_client(websocket):
    """处理客户端连接"""
    player_id = None
    room_id = None
    
    try:
        async for message in websocket:
            try:
                data = json.loads(message)
                action = data.get('action')
                
                if action == 'join':
                    # 加入房间
                    room_code = data.get('room', '').upper() or str(uuid.uuid4())[:8].upper()
                    name = data.get('name', '玩家')
                    
                    room = get_or_create_room(None, room_code)
                    player_id = str(uuid.uuid4())[:8]
                    seat = room.add_player(player_id, name, len(room.players) == 1)
                    
                    connections[player_id] = websocket
                    player_rooms[player_id] = room.room_id
                    room_id = room.room_id
                    
                    # 发送加入成功消息
                    await websocket.send(json.dumps({
                        'action': 'joined',
                        'player_id': player_id,
                        'room_id': room_id,
                        'seat': seat,
                        'state': room.get_state(player_id)
                    }))
                    
                    # 广播给房间内其他人
                    broadcast_to_room(room_id, {
                        'action': 'player_joined',
                        'player': room.players[player_id],
                        'state': room.get_state()
                    }, exclude=player_id)
                    
                    print(f"✅ 玩家 {name} 加入房间 {room_code}, 座位 {seat}")
                
                elif action == 'start_game':
                    # 开始游戏
                    room = get_room_by_player(player_id)
                    if room:
                        success, msg = room.start_game()
                        if success:
                            room.next_round()
                        broadcast_to_room(room.room_id, {
                            'action': 'game_started',
                            'message': msg,
                            'state': room.get_state()
                        })
                
                elif action == 'action':
                    # 玩家行动
                    room = get_room_by_player(player_id)
                    if room:
                        action_type = data.get('action_type')
                        amount = data.get('amount', 0)
                        
                        player = room.players.get(player_id)
                        if player and not player.get('folded') and not player.get('allin'):
                            # 处理玩家行动
                            to_call = room.game_state['current_bet'] - player['bet']
                            
                            if action_type == 'fold':
                                player['folded'] = True
                            elif action_type == 'check':
                                pass  # 可以过牌
                            elif action_type == 'call':
                                call_amt = min(to_call, player['chips'])
                                player['chips'] -= call_amt
                                player['bet'] += call_amt
                                room.game_state['pot'] += call_amt
                                if player['chips'] == 0:
                                    player['allin'] = True
                            elif action_type == 'raise':
                                raise_amt = max(amount, room.game_state['current_bet'] + room.game_state['big_blind'])
                                raise_diff = raise_amt - player['bet']
                                player['chips'] -= raise_diff
                                player['bet'] = raise_amt
                                room.game_state['pot'] += raise_diff
                                room.game_state['current_bet'] = raise_amt
                                if player['chips'] == 0:
                                    player['allin'] = True
                            elif action_type == 'allin':
                                allin_amt = player['chips']
                                player['bet'] += allin_amt
                                player['chips'] = 0
                                room.game_state['pot'] += allin_amt
                                player['allin'] = True
                                if player['bet'] > room.game_state['current_bet']:
                                    room.game_state['current_bet'] = player['bet']
                            
                            # 广播行动结果
                            broadcast_to_room(room.room_id, {
                                'action': 'player_acted',
                                'player_id': player_id,
                                'player_name': player['name'],
                                'action_type': action_type,
                                'amount': amount if action_type == 'raise' else (call_amt if action_type == 'call' else 0),
                                'state': room.get_state()
                            })
                            
                            # 简单的下一玩家逻辑（需要完善）
                            await process_next_player(room)
                
                elif action == 'get_state':
                    # 获取当前状态
                    room = get_room_by_player(player_id)
                    if room:
                        await websocket.send(json.dumps({
                            'action': 'state_update',
                            'state': room.get_state(player_id)
                        }))
                
            except json.JSONDecodeError:
                print("Invalid JSON message")
    
    except Exception as e:
        print(f"Client error: {e}")
    
    finally:
        # 清理连接
        if player_id:
            room = get_room_by_player(player_id)
            if room:
                room.remove_player(player_id)
                broadcast_to_room(room.room_id, {
                    'action': 'player_left',
                    'player_id': player_id,
                    'state': room.get_state()
                })
            
            if player_id in connections:
                del connections[player_id]
            if player_id in player_rooms:
                del player_rooms[player_id]

async def process_next_player(room):
    """处理下一个玩家"""
    player_list = list(room.players.values())
    if not player_list:
        return
    
    # 找到下一个有效的玩家
    current = room.game_state['current_player']
    for i in range(1, len(player_list) + 1):
        idx = (current + i) % len(player_list)
        p = player_list[idx]
        if not p.get('folded') and not p.get('allin') and p['chips'] > 0:
            room.game_state['current_player'] = idx
            # 广播当前行动玩家
            broadcast_to_room(room.room_id, {
                'action': 'current_player',
                'player_id': p['id'],
                'state': room.get_state()
            })
            return
    
    # 所有玩家都已行动，进入下一阶段
    await next_phase(room)

async def next_phase(room):
    """进入下一阶段"""
    # 先收集底池
    for p in room.players.values():
        room.game_state['pot'] += p['bet']
        p['bet'] = 0
    
    room.game_state['current_bet'] = 0
    
    phase = room.game_state['phase']
    
    if phase == 'preflop':
        # 发翻牌
        for _ in range(3):
            room.game_state['community_cards'].append(room.deck.pop())
        room.game_state['phase'] = 'flop'
    elif phase == 'flop':
        # 发转牌
        room.game_state['community_cards'].append(room.deck.pop())
        room.game_state['phase'] = 'turn'
    elif phase == 'turn':
        # 发河牌
        room.game_state['community_cards'].append(room.deck.pop())
        room.game_state['phase'] = 'river'
    elif phase == 'river':
        # 摊牌
        room.game_state['phase'] = 'showdown'
        # 简单的胜负判断
        await evaluate_hands(room)
        return
    else:
        # 开始新的一局
        room.next_round()
        broadcast_to_room(room.room_id, {
            'action': 'new_round',
            'state': room.get_state()
        })
        return
    
    # 重置所有玩家下注
    for p in room.players.values():
        p['bet'] = 0
    
    # 从庄家左边的第一个玩家开始
    room.game_state['current_player'] = (room.game_state['dealer_position'] + 1) % len(room.players)
    
    broadcast_to_room(room.room_id, {
        'action': 'phase_change',
        'phase': room.game_state['phase'],
        'community_cards': room.game_state['community_cards'],
        'state': room.get_state()
    })

async def evaluate_hands(room):
    """评估手牌（简化版）"""
    active = [p for p in room.players.values() if not p.get('folded')]
    if len(active) == 1:
        winner = active[0]
        winner['chips'] += room.game_state['pot']
        broadcast_to_room(room.room_id, {
            'action': 'showdown_result',
            'winners': [winner['id']],
            'hand_type': '对手弃牌',
            'pot': room.game_state['pot'],
            'state': room.get_state()
        })
    else:
        # 简化：随机选一个获胜（完整版需要实现牌型比较）
        winner = random.choice(active)
        winner['chips'] += room.game_state['pot']
        broadcast_to_room(room.room_id, {
            'action': 'showdown_result',
            'winners': [winner['id']],
            'hand_type': '高牌',
            'pot': room.game_state['pot'],
            'state': room.get_state()
        })

async def main():
    port = 8765
    print(f"🎰 德州扑克服务器启动中...")
    print(f"🌐 访问地址: ws://localhost:{port}")
    print(f"   或使用 ngrok: ws://xxx.ngrok.io")
    
    async with serve(handle_client, "0.0.0.0", port):
        print(f"✅ 服务器已就绪!")
        await asyncio.Future()  # 保持运行

if __name__ == "__main__":
    asyncio.run(main())