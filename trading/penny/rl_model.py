"""
DQN (Deep Q-Network) with experience replay and a target network.
Actions: 0=HOLD, 1=BUY, 2=SELL
"""
import os
import random
import collections
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim

from penny.config import (
    STATE_DIM, ACTION_DIM, REPLAY_BUFFER_SIZE,
    BATCH_SIZE, GAMMA, LR, TARGET_UPDATE_FREQ, MODEL_DIR, EPSILON_START,
)

os.makedirs(MODEL_DIR, exist_ok=True)
WEIGHTS_PATH = os.path.join(MODEL_DIR, "dqn.pt")
META_PATH = os.path.join(MODEL_DIR, "meta.pt")

Transition = collections.namedtuple("Transition", ["state", "action", "reward", "next_state", "done"])


class QNetwork(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(STATE_DIM, 128),
            nn.ReLU(),
            nn.Linear(128, 128),
            nn.ReLU(),
            nn.Linear(128, 64),
            nn.ReLU(),
            nn.Linear(64, ACTION_DIM),
        )

    def forward(self, x):
        return self.net(x)


class ReplayBuffer:
    def __init__(self, capacity: int = REPLAY_BUFFER_SIZE):
        self.buf = collections.deque(maxlen=capacity)

    def push(self, *args):
        self.buf.append(Transition(*args))

    def sample(self, n: int) -> list[Transition]:
        return random.sample(self.buf, n)

    def __len__(self):
        return len(self.buf)


class DQNAgent:
    def __init__(self):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.policy_net = QNetwork().to(self.device)
        self.target_net = QNetwork().to(self.device)
        self.target_net.load_state_dict(self.policy_net.state_dict())
        self.target_net.eval()

        self.optimizer = optim.Adam(self.policy_net.parameters(), lr=LR)
        self.buffer = ReplayBuffer()
        self.epsilon = EPSILON_START
        self.steps = 0
        self.episode_rewards: list[float] = []

        self.load()

    # ------------------------------------------------------------------
    def act(self, state: np.ndarray, training: bool = True) -> int:
        if training and random.random() < self.epsilon:
            return random.randint(0, ACTION_DIM - 1)
        t = torch.FloatTensor(state).unsqueeze(0).to(self.device)
        with torch.no_grad():
            q = self.policy_net(t)
        return int(q.argmax().item())

    def remember(self, state, action, reward, next_state, done):
        self.buffer.push(state, action, reward, next_state, done)

    def learn(self):
        if len(self.buffer) < BATCH_SIZE:
            return 0.0

        batch = self.buffer.sample(BATCH_SIZE)
        states = torch.FloatTensor(np.array([t.state for t in batch])).to(self.device)
        actions = torch.LongTensor([t.action for t in batch]).unsqueeze(1).to(self.device)
        rewards = torch.FloatTensor([t.reward for t in batch]).to(self.device)
        next_states = torch.FloatTensor(np.array([t.next_state for t in batch])).to(self.device)
        dones = torch.FloatTensor([t.done for t in batch]).to(self.device)

        current_q = self.policy_net(states).gather(1, actions).squeeze(1)
        with torch.no_grad():
            next_q = self.target_net(next_states).max(1)[0]
            target_q = rewards + GAMMA * next_q * (1 - dones)

        loss = nn.SmoothL1Loss()(current_q, target_q)
        self.optimizer.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(self.policy_net.parameters(), 1.0)
        self.optimizer.step()

        self.steps += 1
        if self.steps % TARGET_UPDATE_FREQ == 0:
            self.target_net.load_state_dict(self.policy_net.state_dict())

        return float(loss.item())

    def decay_epsilon(self, decay: float):
        from penny.config import EPSILON_END
        self.epsilon = max(EPSILON_END, self.epsilon * decay)

    # ------------------------------------------------------------------
    def save(self):
        torch.save(self.policy_net.state_dict(), WEIGHTS_PATH)
        # Plain Python numbers only, so the file loads safely with weights_only=True.
        torch.save({
            "epsilon": float(self.epsilon),
            "steps": int(self.steps),
            "episode_rewards": [float(r) for r in self.episode_rewards[-500:]],
        }, META_PATH)

    def load(self):
        if os.path.exists(WEIGHTS_PATH):
            self.policy_net.load_state_dict(
                torch.load(WEIGHTS_PATH, map_location=self.device, weights_only=True)
            )
            self.target_net.load_state_dict(self.policy_net.state_dict())
            print("[DQN] Loaded existing model weights.")
        if os.path.exists(META_PATH):
            try:
                meta = torch.load(META_PATH, map_location="cpu", weights_only=True)
            except Exception as e:
                print(f"[DQN] Couldn't read training stats ({type(e).__name__}); starting them fresh.")
                return
            self.epsilon = meta.get("epsilon", EPSILON_START)
            self.steps = meta.get("steps", 0)
            self.episode_rewards = meta.get("episode_rewards", [])
            print(f"[DQN] Resumed: epsilon={self.epsilon:.3f}, steps={self.steps}")
