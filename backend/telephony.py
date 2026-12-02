"""Restricted AMI operations. No shell commands, arbitrary contexts or bulk hangup."""
import os
import socket
import uuid


class TelephonyError(RuntimeError):
    pass


class AMI:
    def __init__(self):
        self.username = os.getenv('AMI_USERNAME', '')
        self.password = os.getenv('AMI_PASSWORD', '')
        self.port = int(os.getenv('AMI_PORT', '5038'))

    @property
    def configured(self):
        return bool(self.username and self.password)

    @staticmethod
    def _send(stream, fields):
        for key, value in fields:
            if any(c in str(value) for c in '\r\n'):
                raise ValueError('Invalid AMI field')
        stream.write(('\r\n'.join(f'{k}: {v}' for k, v in fields) + '\r\n\r\n').encode())
        stream.flush()

    @staticmethod
    def _read(stream):
        packet = {}
        for _ in range(200):
            line = stream.readline(8192)
            if not line:
                raise TelephonyError('Asterisk connection closed')
            if line in (b'\r\n', b'\n'):
                if packet:
                    return packet
                continue
            key, sep, value = line.decode('utf-8', 'replace').partition(':')
            if sep:
                packet[key.strip()] = value.strip()
        raise TelephonyError('Invalid Asterisk response')

    def _exchange(self, fields, collect_status=False):
        if not self.configured:
            raise TelephonyError('Asterisk control is not configured')
        try:
            with socket.create_connection(('127.0.0.1', self.port), timeout=5) as connection:
                connection.settimeout(5)
                with connection.makefile('rwb') as stream:
                    stream.readline(8192)  # AMI banner
                    self._send(stream, [('Action', 'Login'), ('Username', self.username),
                                        ('Secret', self.password), ('Events', 'off')])
                    if self._read(stream).get('Response') != 'Success':
                        raise TelephonyError('Asterisk authentication failed')
                    action_id = str(uuid.uuid4())
                    self._send(stream, fields + [('ActionID', action_id)])
                    events = []
                    for _ in range(1000):
                        packet = self._read(stream)
                        if packet.get('ActionID') != action_id:
                            continue
                        if packet.get('Response') == 'Error':
                            raise TelephonyError('Asterisk rejected the operation')
                        if collect_status:
                            if packet.get('Event') == 'Status':
                                events.append(packet)
                            if packet.get('Event') == 'StatusComplete':
                                return events
                        elif packet.get('Response') == 'Success':
                            return packet
                    raise TelephonyError('Asterisk response limit reached')
        except (OSError, TimeoutError) as exc:
            raise TelephonyError('Asterisk control unavailable') from exc

    def originate(self, call_id, digits):
        call_id = str(uuid.UUID(call_id))
        if not digits.isascii() or not digits.isdigit() or len(digits) != 10:
            raise ValueError('Invalid destination')
        return self._exchange([
            ('Action', 'Originate'), ('Channel', f'Local/{digits}@vsa-ai-dial/n'),
            ('Context', 'vsa-ai-session'), ('Exten', 's'), ('Priority', '1'),
            ('Timeout', '30000'), ('Async', 'true'), ('ChannelId', call_id),
            ('OtherChannelId', call_id + '-peer'), ('Variable', '__STUDIO_SESSION=' + call_id),
        ])

    def gateway_status(self):
        """Read only the fixed gateway device state using existing call permissions."""
        result={'endpoint':'android-gw','state':'unknown','connected':None,'in_call':False}
        if not self.configured:
            return {**result,'state':'not_configured'}
        try:
            packet=self._exchange([('Action','Getvar'),('Variable','DEVICE_STATE(PJSIP/android-gw)')])
        except TelephonyError:
            return result
        state=packet.get('Value','').upper()
        online={'NOT_INUSE','INUSE','BUSY','RINGING','RINGINUSE','ONHOLD'}
        if state in online:
            return {**result,'state':'online','connected':True,'in_call':state!='NOT_INUSE'}
        if state=='UNAVAILABLE':
            return {**result,'state':'offline','connected':False}
        return result

    def hangup_dialing(self, call_id):
        call_id = str(uuid.UUID(call_id))
        channels = self._exchange([('Action', 'Status')], collect_status=True)
        matches = [item for item in channels if item.get('Uniqueid') in {call_id, call_id + '-peer'}]
        # Asterisk can expose both Local legs. Ending one tears down this call only.
        if not matches:
            return False
        self._exchange([('Action', 'Hangup'), ('Channel', matches[0]['Channel']), ('Cause', '16')])
        return True
