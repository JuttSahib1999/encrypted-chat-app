#!/usr/bin/env python3
"""
Encrypted Chat Server
A secure chat server with AES-256 encryption for all messages.
Supports multiple concurrent clients.
"""

import socket
import threading
import json
import base64
import os
import logging
import hashlib
from datetime import datetime
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('chat_server.log'),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)


class EncryptedChatServer:
    """Secure chat server with AES-256 encryption"""
    
    def __init__(self, host='127.0.0.1', port=5555, pre_shared_key=None):
        """
        Initialize the chat server
        
        Args:
            host (str): Server host address
            port (int): Server port
            pre_shared_key (str): Pre-shared encryption key
        """
        self.host = host
        self.port = port
        self.server_socket = None
        self.clients = []  # List of (socket, username, address) tuples
        self.clients_lock = threading.Lock()
        
        # Set up encryption key
        if pre_shared_key:
            # Derive 256-bit key from pre-shared key
            self.encryption_key = hashlib.sha256(pre_shared_key.encode()).digest()
        else:
            # Generate random key
            self.encryption_key = os.urandom(32)  # 256 bits
        
        logger.info(f"Server initialized on {host}:{port}")
        logger.info(f"Encryption Key (Base64): {base64.b64encode(self.encryption_key).decode()}")
    
    def _pad_message(self, message):
        """
        Apply PKCS7 padding to message
        
        Args:
            message (bytes): Message to pad
            
        Returns:
            bytes: Padded message
        """
        padder = padding.PKCS7(128).padder()
        padded_data = padder.update(message) + padder.finalize()
        return padded_data
    
    def _unpad_message(self, padded_message):
        """
        Remove PKCS7 padding from message
        
        Args:
            padded_message (bytes): Padded message
            
        Returns:
            bytes: Unpadded message
        """
        unpadder = padding.PKCS7(128).unpadder()
        data = unpadder.update(padded_message) + unpadder.finalize()
        return data
    
    def encrypt_message(self, message):
        """
        Encrypt message using AES-256-CBC
        
        Args:
            message (str): Plain text message
            
        Returns:
            dict: Contains IV and ciphertext
        """
        # Generate random IV
        iv = os.urandom(16)
        
        # Pad message
        padded_message = self._pad_message(message.encode())
        
        # Encrypt
        cipher = Cipher(
            algorithms.AES(self.encryption_key),
            modes.CBC(iv),
            backend=default_backend()
        )
        encryptor = cipher.encryptor()
        ciphertext = encryptor.update(padded_message) + encryptor.finalize()
        
        return {
            'iv': base64.b64encode(iv).decode(),
            'ciphertext': base64.b64encode(ciphertext).decode()
        }
    
    def decrypt_message(self, encrypted_data):
        """
        Decrypt message using AES-256-CBC
        
        Args:
            encrypted_data (dict): Contains IV and ciphertext
            
        Returns:
            str: Decrypted message
        """
        iv = base64.b64decode(encrypted_data['iv'])
        ciphertext = base64.b64decode(encrypted_data['ciphertext'])
        
        # Decrypt
        cipher = Cipher(
            algorithms.AES(self.encryption_key),
            modes.CBC(iv),
            backend=default_backend()
        )
        decryptor = cipher.decryptor()
        padded_message = decryptor.update(ciphertext) + decryptor.finalize()
        
        # Remove padding
        message = self._unpad_message(padded_message)
        return message.decode()
    
    def broadcast_message(self, message, sender_socket=None):
        """
        Broadcast encrypted message to all clients except sender
        
        Args:
            message (str): Message to broadcast
            sender_socket: Socket of the sender (to exclude from broadcast)
        """
        with self.clients_lock:
            for client_socket, username, address in self.clients:
                if client_socket != sender_socket:
                    try:
                        # Encrypt and send
                        encrypted = self.encrypt_message(message)
                        self.send_encrypted_data(client_socket, encrypted)
                    except Exception as e:
                        logger.error(f"Error broadcasting to {username}: {e}")
    
    def send_encrypted_data(self, client_socket, encrypted_data):
        """
        Send encrypted data to client
        
        Args:
            client_socket: Client socket
            encrypted_data (dict): Encrypted message data
        """
        # Convert to JSON and send
        json_data = json.dumps(encrypted_data)
        
        # Send length first (4 bytes)
        message_length = len(json_data)
        client_socket.send(message_length.to_bytes(4, byteorder='big'))
        
        # Send actual data
        client_socket.send(json_data.encode())
    
    def receive_encrypted_data(self, client_socket):
        """
        Receive encrypted data from client
        
        Args:
            client_socket: Client socket
            
        Returns:
            dict: Encrypted message data or None if error
        """
        try:
            # Receive length (4 bytes)
            length_bytes = client_socket.recv(4)
            if not length_bytes:
                return None
            
            message_length = int.from_bytes(length_bytes, byteorder='big')
            
            # Receive actual data
            json_data = b''
            while len(json_data) < message_length:
                chunk = client_socket.recv(min(4096, message_length - len(json_data)))
                if not chunk:
                    return None
                json_data += chunk
            
            return json.loads(json_data.decode())
        
        except Exception as e:
            logger.error(f"Error receiving data: {e}")
            return None
    
    def handle_client(self, client_socket, address):
        """
        Handle individual client connection
        
        Args:
            client_socket: Client socket
            address: Client address
        """
        username = None
        
        try:
            # Send encryption key to client
            key_message = {
                'type': 'key',
                'key': base64.b64encode(self.encryption_key).decode()
            }
            self.send_encrypted_data(client_socket, key_message)
            
            # Receive username
            encrypted_username = self.receive_encrypted_data(client_socket)
            if not encrypted_username:
                client_socket.close()
                return
            
            username_data = json.loads(self.decrypt_message(encrypted_username))
            username = username_data.get('username', 'Unknown')
            
            # Add client to list
            with self.clients_lock:
                self.clients.append((client_socket, username, address))
            
            # Log and broadcast join message
            join_message = f"🟢 {username} joined the chat"
            logger.info(f"Client connected: {username} from {address}")
            self.broadcast_message(join_message, client_socket)
            
            # Send welcome message to client
            welcome = f"Welcome to Encrypted Chat, {username}! 🔐"
            encrypted_welcome = self.encrypt_message(welcome)
            self.send_encrypted_data(client_socket, encrypted_welcome)
            
            # Handle messages from this client
            while True:
                encrypted_data = self.receive_encrypted_data(client_socket)
                
                if not encrypted_data:
                    break
                
                # Decrypt message
                message = self.decrypt_message(encrypted_data)
                message_data = json.loads(message)
                
                if message_data['type'] == 'message':
                    # Format and broadcast
                    formatted_message = f"{username}: {message_data['content']}"
                    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    
                    # Log message
                    logger.info(f"[{timestamp}] {formatted_message}")
                    
                    # Broadcast to all other clients
                    self.broadcast_message(formatted_message, client_socket)
                
                elif message_data['type'] == 'disconnect':
                    break
        
        except Exception as e:
            logger.error(f"Error handling client {username}: {e}")
        
        finally:
            # Remove client and broadcast leave message
            with self.clients_lock:
                self.clients = [(s, u, a) for s, u, a in self.clients if s != client_socket]
            
            if username:
                leave_message = f"🔴 {username} left the chat"
                logger.info(f"Client disconnected: {username}")
                self.broadcast_message(leave_message, client_socket)
            
            client_socket.close()
    
    def start(self):
        """Start the chat server"""
        try:
            # Create server socket
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(5)
            
            print("\n" + "="*60)
            print("🔐 ENCRYPTED CHAT SERVER")
            print("="*60)
            print(f"Server running on {self.host}:{self.port}")
            print(f"Encryption: AES-256-CBC")
            print(f"Encryption Key: {base64.b64encode(self.encryption_key).decode()}")
            print("="*60)
            print("Waiting for clients to connect...\n")
            
            # Accept client connections
            while True:
                client_socket, address = self.server_socket.accept()
                
                # Handle client in new thread
                client_thread = threading.Thread(
                    target=self.handle_client,
                    args=(client_socket, address)
                )
                client_thread.daemon = True
                client_thread.start()
        
        except KeyboardInterrupt:
            print("\n\n🛑 Server shutting down...")
            logger.info("Server shutdown requested")
        
        except Exception as e:
            logger.error(f"Server error: {e}")
        
        finally:
            if self.server_socket:
                self.server_socket.close()
            logger.info("Server stopped")


def main():
    """Main function to start the server"""
    
    print("\n" + "="*60)
    print("🔐 ENCRYPTED CHAT SERVER SETUP")
    print("="*60)
    
    # Server configuration
    host = input("Enter server host [127.0.0.1]: ").strip() or "127.0.0.1"
    
    port_input = input("Enter server port [5555]: ").strip()
    port = int(port_input) if port_input else 5555
    
    # Encryption key option
    print("\n🔑 Encryption Key Setup:")
    print("1. Use pre-shared key (clients need to know this)")
    print("2. Generate random key (will be shared automatically)")
    
    key_choice = input("\nChoice [2]: ").strip() or "2"
    
    pre_shared_key = None
    if key_choice == "1":
        pre_shared_key = input("Enter pre-shared key: ").strip()
        if not pre_shared_key:
            print("❌ Key cannot be empty. Using random key instead.")
            pre_shared_key = None
    
    # Create and start server
    server = EncryptedChatServer(host, port, pre_shared_key)
    server.start()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 Goodbye!")
    except Exception as e:
        print(f"\n❌ Error: {e}")
