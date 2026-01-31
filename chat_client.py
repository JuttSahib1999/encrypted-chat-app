#!/usr/bin/env python3
"""
Encrypted Chat Client
A secure chat client with AES-256 encryption.
"""

import socket
import threading
import json
import base64
import sys
import hashlib
from datetime import datetime
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding


class EncryptedChatClient:
    """Secure chat client with AES-256 encryption"""
    
    def __init__(self, host='127.0.0.1', port=5555):
        """
        Initialize the chat client
        
        Args:
            host (str): Server host address
            port (int): Server port
        """
        self.host = host
        self.port = port
        self.client_socket = None
        self.encryption_key = None
        self.username = None
        self.running = False
    
    def _pad_message(self, message):
        """Apply PKCS7 padding to message"""
        padder = padding.PKCS7(128).padder()
        padded_data = padder.update(message) + padder.finalize()
        return padded_data
    
    def _unpad_message(self, padded_message):
        """Remove PKCS7 padding from message"""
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
        import os
        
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
    
    def send_encrypted_data(self, encrypted_data):
        """
        Send encrypted data to server
        
        Args:
            encrypted_data (dict): Encrypted message data
        """
        # Convert to JSON and send
        json_data = json.dumps(encrypted_data)
        
        # Send length first (4 bytes)
        message_length = len(json_data)
        self.client_socket.send(message_length.to_bytes(4, byteorder='big'))
        
        # Send actual data
        self.client_socket.send(json_data.encode())
    
    def receive_encrypted_data(self):
        """
        Receive encrypted data from server
        
        Returns:
            dict: Encrypted message data or None if error
        """
        try:
            # Receive length (4 bytes)
            length_bytes = self.client_socket.recv(4)
            if not length_bytes:
                return None
            
            message_length = int.from_bytes(length_bytes, byteorder='big')
            
            # Receive actual data
            json_data = b''
            while len(json_data) < message_length:
                chunk = self.client_socket.recv(min(4096, message_length - len(json_data)))
                if not chunk:
                    return None
                json_data += chunk
            
            return json.loads(json_data.decode())
        
        except Exception as e:
            return None
    
    def receive_messages(self):
        """Continuously receive messages from server"""
        while self.running:
            try:
                encrypted_data = self.receive_encrypted_data()
                
                if not encrypted_data:
                    print("\n❌ Connection to server lost")
                    self.running = False
                    break
                
                # Check if it's a key message
                if encrypted_data.get('type') == 'key':
                    continue  # Already processed during connection
                
                # Decrypt and display message
                message = self.decrypt_message(encrypted_data)
                timestamp = datetime.now().strftime("%H:%M:%S")
                print(f"\n[{timestamp}] {message}")
                print("You: ", end='', flush=True)
            
            except Exception as e:
                if self.running:
                    print(f"\n❌ Error receiving message: {e}")
                break
    
    def send_message(self, message_content):
        """
        Send encrypted message to server
        
        Args:
            message_content (str): Message to send
        """
        try:
            # Create message object
            message_data = {
                'type': 'message',
                'content': message_content
            }
            
            # Encrypt and send
            encrypted = self.encrypt_message(json.dumps(message_data))
            self.send_encrypted_data(encrypted)
        
        except Exception as e:
            print(f"❌ Error sending message: {e}")
    
    def connect(self, username):
        """
        Connect to the chat server
        
        Args:
            username (str): Username for this client
            
        Returns:
            bool: True if connected successfully
        """
        try:
            self.username = username
            
            # Connect to server
            self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.client_socket.connect((self.host, self.port))
            
            # Receive encryption key
            key_data = self.receive_encrypted_data()
            if not key_data or key_data.get('type') != 'key':
                print("❌ Failed to receive encryption key")
                return False
            
            # Set encryption key
            self.encryption_key = base64.b64decode(key_data['key'])
            
            # Send username (encrypted)
            username_data = {
                'username': username
            }
            encrypted_username = self.encrypt_message(json.dumps(username_data))
            self.send_encrypted_data(encrypted_username)
            
            # Start receiving messages
            self.running = True
            receive_thread = threading.Thread(target=self.receive_messages)
            receive_thread.daemon = True
            receive_thread.start()
            
            return True
        
        except Exception as e:
            print(f"❌ Connection error: {e}")
            return False
    
    def disconnect(self):
        """Disconnect from the server"""
        try:
            if self.running:
                # Send disconnect message
                disconnect_data = {
                    'type': 'disconnect'
                }
                encrypted = self.encrypt_message(json.dumps(disconnect_data))
                self.send_encrypted_data(encrypted)
                
                self.running = False
        except:
            pass
        
        finally:
            if self.client_socket:
                self.client_socket.close()
    
    def start(self):
        """Start the chat client"""
        print("\n" + "="*60)
        print("🔐 ENCRYPTED CHAT CLIENT")
        print("="*60)
        print("Encryption: AES-256-CBC")
        print("="*60)
        
        # Get username
        username = input("\nEnter your username: ").strip()
        if not username:
            print("❌ Username cannot be empty")
            return
        
        # Connect to server
        print(f"\n🔄 Connecting to {self.host}:{self.port}...")
        
        if not self.connect(username):
            return
        
        print(f"✅ Connected successfully!")
        print(f"🔐 All messages are encrypted with AES-256")
        print("\n" + "="*60)
        print("Type your messages below. Type '/quit' to exit.")
        print("="*60 + "\n")
        
        # Send messages
        try:
            while self.running:
                message = input("You: ").strip()
                
                if not message:
                    continue
                
                if message.lower() == '/quit':
                    print("\n👋 Disconnecting...")
                    break
                
                if message.lower() == '/help':
                    print("\n📋 Available commands:")
                    print("  /quit  - Exit the chat")
                    print("  /help  - Show this help message")
                    print("  /clear - Clear the screen")
                    continue
                
                if message.lower() == '/clear':
                    # Clear screen
                    print("\033[H\033[J", end="")
                    continue
                
                # Send message
                self.send_message(message)
        
        except KeyboardInterrupt:
            print("\n\n🛑 Interrupted")
        
        finally:
            self.disconnect()
            print("👋 Goodbye!\n")


def main():
    """Main function to start the client"""
    
    print("\n" + "="*60)
    print("🔐 ENCRYPTED CHAT CLIENT SETUP")
    print("="*60)
    
    # Server configuration
    host = input("Enter server host [127.0.0.1]: ").strip() or "127.0.0.1"
    
    port_input = input("Enter server port [5555]: ").strip()
    port = int(port_input) if port_input else 5555
    
    # Create and start client
    client = EncryptedChatClient(host, port)
    client.start()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 Goodbye!")
    except Exception as e:
        print(f"\n❌ Error: {e}")
