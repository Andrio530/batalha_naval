import socket
import threading
import time
import random
import sys
import json

# --- Constantes ---
# Usamos 9000/9001 para evitar bloqueios comuns do Windows na porta 5000
UDP_PORT = 9000
TCP_PORT = 9001
GRID_SIZE = 10
# Se o seu IP é 192.168.56.1, o broadcast é:
BROADCAST_IP = '192.168.56.255'
ACTION_INTERVAL = 10

# --- Validação de Inicialização ---
if len(sys.argv) < 3:
    print("---------------------------------------------------------")
    print("ERRO: Faltam argumentos.")
    print("USO: python batalha_naval.py <NOME> <SEU_IP>")
    print("---------------------------------------------------------")
    print("Exemplo Windows: python batalha_naval.py player1 192.168.56.1")
    print("Exemplo VM Linux: python3 batalha_naval.py player2 192.168.56.101")
    print("---------------------------------------------------------")
    sys.exit(1)

player_id = sys.argv[1]
my_ip = sys.argv[2]  # O script vai usar estritamente este IP

# --- Variáveis Globais do Jogo ---
participants = {player_id: my_ip}
participants_lock = threading.Lock()
my_ship_position = (random.randint(0, GRID_SIZE - 1), random.randint(0, GRID_SIZE - 1))

# Placar
shots_hit = set()
times_hit = 0
game_running = True

# Fila de Ação (Menu -> Thread de Envio)
next_action = None
next_action_lock = threading.Lock()

# Sinalizadores de Rede
tcp_listener_ready = threading.Event()
udp_listener_ready = threading.Event()

def hello_world():
    print("Hello World")

# --- Funções Auxiliares ---

def update_participants(new_participants_map):
    """Mescla o dicionário de participantes recebido com o local."""
    updated = False
    with participants_lock:
        for p_id, p_ip in new_participants_map.items():
            if p_id != player_id and p_id not in participants:
                participants[p_id] = p_ip
                updated = True
    
    if updated:
        print(f"\r[!] Lista de participantes atualizada! Digite 'atualizar' para ver.\n> ", end="")

def find_id_by_ip(ip):
    """Encontra o ID do jogador com base no IP."""
    with participants_lock:
        for p_id, p_ip in participants.items():
            if p_ip == ip:
                return p_id
    return None

# --- Listeners de Rede ---

def tcp_client_handler(conn, addr):
    """Lida com conexões TCP recebidas."""
    global times_hit
    try:
        with conn:
            data = conn.recv(1024).decode()
            if not data: return
            
            print(f"\n[<] TCP recebido de {addr[0]}: {data}")

            if data.startswith("participantes:"):
                try:
                    json_str = data.split(":", 1)[1].strip()
                    received_map = json.loads(json_str)
                    update_participants(received_map)
                except Exception as e:
                    print(f"[!] Erro ao ler lista de participantes: {e}")
            
            elif data.startswith("scout:"):
                # Formato scout:x,y
                try:
                    parts = data.split(":")
                    coords = parts[1].split(",")
                    x, y = int(coords[0]), int(coords[1])
                    
                    sender_id = find_id_by_ip(addr[0]) or "Desconhecido"

                    if (x, y) == my_ship_position:
                        print(f"[!] ATENÇÃO: Fomos atingidos (scout) por {sender_id}!")
                        times_hit += 1
                        conn.sendall(b"hit")
                    else:
                        dx = 1 if my_ship_position[0] > x else -1
                        dy = 1 if my_ship_position[1] > y else -1
                        response = f"info:{dx},{dy}"
                        print(f"[>] Respondendo 'scout' para {sender_id}: {response}")
                        conn.sendall(response.encode())
                except Exception as e:
                    print(f"[!] Erro ao processar scout: {e}")

            elif data.startswith("hit"):
                sender_id = find_id_by_ip(addr[0])
                if sender_id:
                    print(f"[!] SUCESSO: Você acertou o navio de {sender_id}!")
                    shots_hit.add(sender_id)

    except Exception as e:
        print(f"[!] Erro no handler TCP: {e}")

def tcp_listener():
    """Servidor TCP na porta 9001."""
    global game_running
    print(f"[*] Iniciando TCP na porta {TCP_PORT} em {my_ip}...")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as tcp_socket:
            tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            # Bind EXATO no IP fornecido para evitar erros de interface
            tcp_socket.bind((my_ip, TCP_PORT))
            tcp_socket.listen()
            
            tcp_listener_ready.set() # Avisa que está pronto

            while game_running:
                try:
                    conn, addr = tcp_socket.accept()
                    t = threading.Thread(target=tcp_client_handler, args=(conn, addr))
                    t.daemon = True
                    t.start()
                except OSError:
                    break # Socket fechado ao sair
    except Exception as e:
        print(f"[!!] ERRO CRÍTICO TCP (Porta em uso?): {e}")
        game_running = False
        tcp_listener_ready.set() # Libera para não travar o programa

def udp_listener():
    """Servidor UDP na porta 9000."""
    global times_hit, game_running
    print(f"[*] Iniciando UDP na porta {UDP_PORT} em {my_ip}...")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp_socket:
            udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            # Bind EXATO no IP fornecido
            udp_socket.bind((my_ip, UDP_PORT))
            
            udp_listener_ready.set() # Avisa que está pronto

            while game_running:
                try:
                    message, addr = udp_socket.recvfrom(1024)
                    msg_str = message.decode()
                    sender_ip = addr[0]

                    # Se vier do meu próprio IP, ignoro
                    if sender_ip == my_ip:
                        continue

                    # Parse básico da mensagem
                    if ":" in msg_str:
                        parts = msg_str.split(":", 1)
                        command = parts[0]
                        payload = parts[1]
                    else:
                        command = msg_str
                        payload = ""

                    # --- Lógica de Comandos ---
                    
                    if command == "Conectando":
                        # Payload aqui é o ID do jogador
                        new_id = payload
                        if new_id != player_id:
                            if new_id not in participants:
                                print(f"\n[<] Novo jogador detectado: {new_id} ({sender_ip})")
                                update_participants({new_id: sender_ip})
                                
                                # 1. Manda minha lista via TCP
                                with participants_lock:
                                    p_json = json.dumps(participants)
                                send_tcp_message(sender_ip, f"participantes: {p_json}")

                                # 2. Manda meu 'Conectando' de volta (Unicast) para garantir que ele me veja
                                send_udp_unicast(f"Conectando:{player_id}", sender_ip)

                    elif command == "shot":
                        # Payload: x,y
                        try:
                            coords = payload.split(",")
                            x, y = int(coords[0]), int(coords[1])
                            sender_id = find_id_by_ip(sender_ip) or "Alguém"

                            print(f"\n[<] Tiro recebido de {sender_id} em ({x},{y})")
                            
                            if (x, y) == my_ship_position:
                                print(f"[!] ATENÇÃO: Fomos atingidos por {sender_id}!")
                                times_hit += 1
                                send_tcp_message(sender_ip, "hit")
                        except ValueError:
                            pass

                    elif command == "moved":
                        sender_id = find_id_by_ip(sender_ip)
                        if sender_id:
                            print(f"\n[<] Jogador {sender_id} se moveu.")

                    elif command == "saindo":
                        sender_id = find_id_by_ip(sender_ip)
                        if sender_id:
                            print(f"\n[<] Jogador {sender_id} saiu do jogo.")
                            with participants_lock:
                                if sender_id in participants:
                                    del participants[sender_id]

                except OSError:
                    break
    except Exception as e:
        print(f"[!!] ERRO CRÍTICO UDP (Porta em uso?): {e}")
        game_running = False
        udp_listener_ready.set()

# --- Funções de Envio ---

def send_udp_broadcast(message):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            # É importante fazer bind na interface de saída correta
            s.bind((my_ip, 0)) 
            s.sendto(message.encode(), (BROADCAST_IP, UDP_PORT))
    except Exception as e:
        print(f"[!] Erro broadcast: {e}")

def send_udp_unicast(message, target_ip):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind((my_ip, 0))
            s.sendto(message.encode(), (target_ip, UDP_PORT))
    except Exception as e:
        print(f"[!] Erro unicast: {e}")

def send_tcp_message(target_ip, message):
    """Envia mensagem TCP sem esperar resposta (Fire & Forget)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.bind((my_ip, 0)) # Garante saída pela interface correta
            s.connect((target_ip, TCP_PORT))
            s.sendall(message.encode())
    except Exception as e:
        print(f"[!] Falha TCP para {target_ip}: {e}")

def send_tcp_request(target_ip, message):
    """Envia mensagem TCP e espera resposta (Request/Response)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(3)
            s.bind((my_ip, 0))
            s.connect((target_ip, TCP_PORT))
            s.sendall(message.encode())
            response = s.recv(1024).decode()
            return response
    except Exception as e:
        print(f"[!] Falha Request TCP para {target_ip}: {e}")
        return None

# --- Lógica do Jogo ---

def join_game():
    print(">>> Enviando 'Conectando' para a rede...")
    send_udp_broadcast(f"Conectando:{player_id}")

def print_game_state():
    print("\n=============================")
    print(f" JOGADOR: {player_id}")
    print(f" MEU IP: {my_ip}")
    print(f" MEU NAVIO: {my_ship_position}")
    print(f" PLACAR: {len(shots_hit)} acertos | {times_hit} sofridos")
    with participants_lock:
        print(f" OPONENTES: {participants}")
    print("=============================\n")

def action_sender_loop():
    """Consome a ação agendada pelo usuário a cada 10s."""
    global my_ship_position, next_action
    
    while game_running:
        time.sleep(ACTION_INTERVAL)
        
        action_to_send = None
        with next_action_lock:
            if next_action:
                action_to_send = next_action
                next_action = None
        
        if action_to_send:
            print(f"\n--- [Timer] Processando: {action_to_send} ---")
            parts = action_to_send.split()
            cmd = parts[0].lower()

            try:
                if cmd == 'shot':
                    # shot x y -> UDP shot:x,y
                    x, y = parts[1], parts[2]
                    print(f"[>] Atirando em ({x},{y})...")
                    send_udp_broadcast(f"shot:{x},{y}")
                
                elif cmd == 'move':
                    # move + X -> UDP moved (e atualiza local)
                    direction = parts[1]
                    axis = parts[2].upper()
                    ox, oy = my_ship_position
                    
                    val = 1 if direction == '+' else -1
                    nx, ny = ox, oy
                    
                    if axis == 'X': nx = (ox + val) % GRID_SIZE
                    else: ny = (oy + val) % GRID_SIZE
                    
                    my_ship_position = (nx, ny)
                    print(f"[>] Movendo para {my_ship_position}")
                    send_udp_broadcast("moved")
                    print("[!] Penalidade de movimento: +10s de espera")
                    time.sleep(ACTION_INTERVAL)

                elif cmd == 'scout':
                    # scout x y IP -> TCP scout:x,y
                    x, y = parts[1], parts[2]
                    target_identifier = parts[3]
                    
                    # Tenta achar o IP pelo ID ou usa o IP direto
                    target_ip = None
                    with participants_lock:
                        if target_identifier in participants:
                            target_ip = participants[target_identifier]
                        elif target_identifier in participants.values():
                            target_ip = target_identifier
                    
                    if target_ip:
                        print(f"[>] Scout em {target_identifier} ({x},{y})...")
                        resp = send_tcp_request(target_ip, f"scout:{x},{y}")
                        if resp:
                            if "hit" in resp:
                                print(f"[!!!] SCOUT CONFIRMA: ACERTOU {target_identifier}!")
                                shots_hit.add(target_identifier)
                            elif "info" in resp:
                                print(f"[i] Dica de {target_identifier}: {resp}")
                    else:
                        print("[!] Alvo não encontrado. Ação cancelada.")

            except Exception as e:
                print(f"[!] Erro ao executar ação: {e}")
        else:
            print(f"\r[{ACTION_INTERVAL}s] Aguardando comando... > ", end="")

def exit_game():
    global game_running
    if game_running:
        game_running = False
        print("\nSaindo... Avisando outros jogadores.")
        send_udp_broadcast("saindo")
        time.sleep(1)
        score = len(shots_hit) - times_hit
        print(f"\n--- FIM DE JOGO ---\nScore Final: {score}\n")

# --- MAIN ---

if __name__ == "__main__":
    print(f"--- BATALHA NAVAL P2P ({my_ip}) ---")
    
    # Inicia Threads
    t_udp = threading.Thread(target=udp_listener, daemon=True)
    t_tcp = threading.Thread(target=tcp_listener, daemon=True)
    t_action = threading.Thread(target=action_sender_loop, daemon=True)
    
    t_udp.start()
    t_tcp.start()
    t_action.start()

    print("[...] Inicializando rede...")
    if not udp_listener_ready.wait(timeout=5) or not tcp_listener_ready.wait(timeout=5):
        print("[!!] ERRO: Timeout ao iniciar rede. Verifique se o IP está correto e as portas 9000/9001 estão livres.")
        game_running = False
        sys.exit(1)

    print("[OK] Rede pronta!")
    join_game()
    print_game_state()

    try:
        while True:
            print("\nCOMANDOS: shot <x> <y> | scout <x> <y> <id> | move <+|-> <X|Y> | atualizar | sair")
            cmd = input("> ").strip()
            
            if not cmd: continue
            
            if cmd == 'sair':
                break
            elif cmd == 'atualizar':
                print_game_state()
            else:
                # Validação básica antes de agendar
                parts = cmd.split()
                if len(parts) > 0 and parts[0] in ['shot', 'scout', 'move']:
                    with next_action_lock:
                        if next_action:
                            print("[!] Já existe uma ação na fila. Aguarde o timer.")
                        else:
                            next_action = cmd
                            print("[OK] Ação agendada.")
                else:
                    print("[!] Comando inválido.")
    except KeyboardInterrupt:
        pass
    finally:
        exit_game()