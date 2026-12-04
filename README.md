# Firewall, DMZ e Defense in Depth no Kathará

Laboratório de segurança de redes desenvolvido no **Kathará**, com foco em firewall, DMZ, filtragem de tráfego e Defense in Depth.

## 1. Sobre o trabalho

Neste laboratório foi montada no Kathará uma rede com LAN, DMZ, rede de gerenciamento, um roteador de borda (`r0`) e um firewall (`fw`).

A ideia é começar com a rede funcionando normalmente e, depois, aplicar regras de segurança para controlar quais comunicações podem ou não passar pelo firewall. Também são feitos testes em diferentes camadas da rede, usando MAC, IP, ICMP e portas TCP/UDP.

A topologia parte do laboratório da Task anterior e foi ampliada com o Squid na LAN e o NGINX Reverse Proxy na DMZ.

## 2. Topologia e endereçamento

| Dispositivo | Endereço | Função |
|---|---|---|
| `r0/eth0` | `198.51.100.2/30` | Enlace entre o roteador e o firewall |
| `fw/eth0` | `198.51.100.1/30` | Interface WAN do firewall |
| `fw/eth1` | `10.0.1.1/24` | Gateway da LAN |
| `fw/eth2` | `10.0.2.1/24` | Gateway da DMZ |
| `fw/eth3` | `10.0.3.1/24` | Gateway da rede de gerenciamento |
| `pc1` | `10.0.1.10/24` | Estação da LAN |
| `pc2` | `10.0.1.11/24` | Estação da LAN |
| `proxy` | `10.0.1.20/24` | Squid Forward Proxy da LAN |
| `web` | `10.0.2.10/24` | Servidor Web, acessível somente pelo `rp` |
| `rp` | `10.0.2.20/24` | NGINX Reverse Proxy da DMZ |
| `dns` | `10.0.2.11/24` | Servidor DNS da DMZ |
| `adm` | `10.0.3.10/24` | Máquina de gerenciamento |

Gateways: LAN `10.0.1.1`, DMZ `10.0.2.1`, MGMT `10.0.3.1`; o firewall usa `198.51.100.2` (`r0`) como próximo salto. A interface `r0/eth1` é a interface externa bridged do Kathará.

## 3. Como iniciar o laboratório

Na primeira inicialização, construa a imagem local do NGINX e inicie o laboratório:

```bash
docker build -t firewall-lab/rp-nginx:local ./rp
kathara lstart
```

Para entrar em um dispositivo:

```bash
kathara connect pc1
kathara connect pc2
kathara connect web
kathara connect dns
kathara connect fw
kathara connect r0
```

Para encerrar o laboratório:

```bash
kathara lclean
```

## 4. Baseline da rede

Antes de aplicar as regras restritivas, a primeira etapa é verificar se o endereçamento e o roteamento estão funcionando.

No firewall, as regras podem ser temporariamente limpas e as políticas deixadas como `ACCEPT`:

```bash
iptables -F
iptables -X
iptables -t nat -F
iptables -t nat -X
iptables -P INPUT ACCEPT
iptables -P FORWARD ACCEPT
iptables -P OUTPUT ACCEPT
sysctl -w net.ipv4.ip_forward=1
```

No `r0`, o NAT de saída precisa continuar ativo:

```bash
iptables -t nat -A POSTROUTING -o eth1 -s 10.0.0.0/16 -j MASQUERADE
```

Alguns testes que podem ser feitos a partir do `pc1`:

```bash
ping -c 3 10.0.1.1
ping -c 3 10.0.2.11
curl --noproxy '*' http://10.0.2.20/
```

Para testar o DNS:

```bash
dig @10.0.2.11 lab.test
```

E, caso o ambiente esteja com acesso externo funcionando:

```bash
ping -c 3 8.8.8.8
curl -I http://example.org/
```

Também é possível acompanhar os pacotes no firewall com:

```bash
tcpdump -ni any
```

Essa etapa serve para confirmar que a rede funciona antes de começar os bloqueios.

## 5. Firewall de perímetro

Depois da baseline, o `fw.startup` aplica a política de segurança.

A ideia principal é usar **default deny**: o tráfego é bloqueado por padrão e só é liberado quando existe uma regra permitindo.

As políticas principais são:

```bash
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT ACCEPT
```

O firewall também aceita pacotes de conexões que já foram estabelecidas:

```bash
iptables -A FORWARD -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
```

Isso permite, por exemplo, que o `pc1` inicie uma conexão com a Internet e receba a resposta normalmente, sem precisar liberar novas conexões vindas da Internet para a LAN.

A política final fica assim:

| Comunicação | Política |
|---|---|
| LAN → Internet | Permitida somente para `proxy` iniciar HTTP/HTTPS |
| LAN → DNS da DMZ | Permitida em UDP/TCP 53 |
| LAN → `web` direto | Bloqueada |
| Internet → `rp` | Permitida em TCP 80 pelo DNAT do `r0` |
| Internet → `web` direto | Bloqueada |
| Internet → LAN | Bloqueada |
| DMZ → LAN em novas conexões | Bloqueada |
| Respostas de conexões permitidas | Permitidas |

As regras podem ser conferidas com:

```bash
iptables -L FORWARD -n -v --line-numbers
```

## 6. Testes da política de perímetro

### LAN para Internet

Os clientes usam o proxy configurado em `http_proxy` e `https_proxy`. Teste a navegação por ele:

```bash
env | grep -i proxy
curl -I http://example.org/
curl -I https://example.org/
```

O firewall bloqueia conexões diretas dos PCs para a Internet; somente `proxy` inicia esse tráfego.

### LAN para a DMZ

A consulta ao DNS continua permitida:

```bash
dig @10.0.2.11 lab.test
```

O acesso direto da LAN ao servidor Web deve falhar. O caminho HTTP permitido é via NGINX Reverse Proxy.

### Internet para o Reverse Proxy

O `r0` faz DNAT da porta TCP 80 para o NGINX Reverse Proxy (`10.0.2.20`). O firewall permite esse fluxo para `rp`; o NGINX encaminha as requisições a `web` (`10.0.2.10`). O acesso externo direto a `web` deve falhar.

A regra de DNAT no `r0` e a permissão correspondente no firewall estão em `r0.startup` e `fw/root/firewall/perimeter.sh`. A validação completa desse caminho, incluindo a tentativa direta, esta na seção 13.

## 7. L2 — bloqueio do PC2 pelo endereço MAC

Nesse experimento, o `pc2` é tratado como um dispositivo comprometido.

Primeiro é necessário descobrir o MAC da interface dele:

```bash
ip link show eth0
```

Também é possível verificar pelo firewall:

```bash
ip neigh show 10.0.1.11
```

O MAC é fixado no `lab.conf` para tornar o teste reproduzível. O script `fw/root/firewall/l2_block_pc2.sh` usa esse MAC; confira-o com `ip link show eth0` em `pc2`.

A regra de bloqueio é:

```bash
iptables -I FORWARD 1 -i eth1 -m mac --mac-source MAC_DO_PC2 -j DROP
```

Antes da regra, `pc1` e `pc2` devem conseguir gerar tráfego normalmente. Depois da regra, o esperado é que o `pc2` seja bloqueado e o `pc1` continue funcionando.

Exemplos de teste:

```bash
ping -c 3 10.0.2.11
```

O tráfego pode ser observado no firewall com:

```bash
tcpdump -eni eth1
```

O endereço MAC funciona apenas no enlace local. Quando um pacote passa por um roteador, o cabeçalho de camada 2 é trocado. Por isso, o MAC original do `pc2` não acompanha o pacote durante todo o caminho até a Internet.

Nesse laboratório o firewall consegue ver o MAC do `pc2` porque ele está diretamente ligado à LAN. Também é importante lembrar que um endereço MAC pode ser falsificado, então esse tipo de bloqueio não deve ser usado como única proteção.

## 8. L3 — ICMP e bloqueio por IP

### 8.1 Bloqueio de ICMP

Primeiro, teste o `ping` do `pc1` para o servidor DNS da DMZ:

```bash
ping -c 4 10.0.2.11
```

No firewall, o ICMP pode ser acompanhado com:

```bash
tcpdump -ni any icmp
```

Depois é aplicada a regra:

```bash
iptables -I FORWARD 1 -i eth1 -o eth2 -p icmp -j DROP
```

Ao repetir o `ping`, ele deve deixar de funcionar.

A regra bloqueia apenas ICMP. A consulta DNS por UDP continua funcionando:

```bash
dig @10.0.2.11 lab.test
```



### 8.2 Bloqueio de um destino IP

Para representar um destino que a organização decidiu bloquear, pode ser usado um endereço do próprio laboratório.

Exemplo:

```bash
iptables -I FORWARD 1 -i eth1 -s 10.0.1.0/24 -d 10.0.2.11 -j DROP
dig +time=2 +tries=1 @10.0.2.11 lab.test
```

Depois da regra, o acesso da LAN ao endereço `10.0.2.11` deve ser bloqueado.

Um bloqueio por IP tem algumas limitações. Um domínio pode usar vários endereços, o endereço pode mudar com o tempo e um mesmo IP pode hospedar vários sites. Por isso, bloquear somente um IP não é uma solução completa para controlar o acesso a um site.

## 9. L4 — bloqueio por portas

Para representar uma política de bloqueio de serviços P2P, foram usadas as portas TCP e UDP de `6881` até `6889`, uma faixa tradicionalmente associada ao BitTorrent.

As regras são:

```bash
iptables -A FORWARD -p tcp --dport 6881:6889 -j DROP
iptables -A FORWARD -p udp --dport 6881:6889 -j DROP
```

Para testar, abra temporariamente a porta 6881 no firewall local de `web`, somente para a LAN (TCP e UDP):

```bash
iptables -I INPUT 1 -i eth0 -s 10.0.1.0/24 -p tcp --dport 6881 -j ACCEPT
iptables -I INPUT 1 -i eth0 -s 10.0.1.0/24 -p udp --dport 6881 -j ACCEPT
```

```bash
nc -lvkp 6881
```

No `pc1`:

```bash
nc -vz -w 2 10.0.2.10 6881
```

Depois de aplicar a regra, as conexões nessa porta devem ser bloqueadas. Ao terminar, remova as permissões temporárias no `web`:

```bash
iptables -D INPUT -i eth0 -s 10.0.1.0/24 -p tcp --dport 6881 -j ACCEPT
iptables -D INPUT -i eth0 -s 10.0.1.0/24 -p udp --dport 6881 -j ACCEPT
```

Esse tipo de regra também tem limitações. Um programa P2P pode usar outras portas ou escolher portas dinamicamente. Então bloquear uma faixa de portas ajuda, mas não garante que uma aplicação específica seja totalmente impedida de funcionar.

## 10. Controle na camada de aplicação (L7)

Para L7, uma possibilidade seria usar um **WAF (Web Application Firewall)** na frente do servidor Web.

Diferente das regras anteriores, que olham principalmente MAC, IP, protocolo e porta, um WAF consegue analisar informações da própria aplicação Web, como URL, método HTTP, cabeçalhos, parâmetros e corpo da requisição.

Um exemplo seria permitir:

```text
/public
```

e bloquear:

```text
/admin
```

mesmo que os dois caminhos usem o mesmo IP e a mesma porta.

Uma tecnologia que poderia ser usada nesse cenário é o ModSecurity com regras do OWASP Core Rule Set. Outra opção seria utilizar proxy, filtragem DNS ou um NGFW, dependendo do tipo de controle desejado.

Na Task anterior, esse controle era conceitual. Nesta Task, o NGINX implementa controles HTTP na camada de aplicação.

## 11. Defense in Depth

Mesmo que o servidor Web da DMZ seja comprometido, isso não significa que o atacante terá acesso direto ao `pc1` e ao `pc2`.

O servidor Web está em uma rede separada da LAN. Além disso, o firewall não permite novas conexões da DMZ para a LAN.

Nesse caso, ainda existem várias camadas de proteção:

- separação entre LAN e DMZ;
- firewall com política default deny;
- filtragem por IP, protocolo e porta;
- controle stateful das conexões;
- regras e permissões nos próprios serviços;
- rede de gerenciamento separada;
- monitoramento dos pacotes e logs.

A ideia de **Defense in Depth** é justamente não depender de uma única proteção. Se uma camada falhar, as outras ainda podem limitar o que um atacante consegue alcançar dentro da rede.


## 12. Forward Proxy com Squid

O nó `proxy` fica na LAN (`10.0.1.20`) e escuta na porta TCP `3128`. O startup instala o Squid, copia os arquivos versionados de `proxy/root/squid/` e inicia o serviço. A primeira inicialização precisa de acesso a rede de pacotes. O Squid usa `1.1.1.1` como DNS upstream.

Os nós `pc1` e `pc2` configuram `http_proxy` e `https_proxy` para `http://10.0.1.20:3128` nos shells interativos. O firewall permite que somente o proxy inicie conexões para a Internet; assim, os clientes não contornam o controle por uma conexão direta. A ACL `local_clients` autoriza apenas `10.0.1.10` e `10.0.1.11`. A ACL `blocked_domains` bloqueia `example.com` e seus subdomínios, listados em `proxy/root/squid/blocked_domains.txt`.

### Testes de acesso, ACL e logs

Depois de iniciar o laboratório, conecte-se a `pc1` ou `pc2` e confira as variáveis do proxy. Os comandos seguintes testam acesso HTTP, HTTPS e bloqueio por domínio:

```bash
env | grep -i proxy
curl -I http://example.org/
curl -I https://example.org/
curl -I http://example.com/
```

As requisições a `example.org` devem passar pelo Squid quando o destino estiver acessível; `example.com` deve retornar 403. HTTPS usa `CONNECT`: o Squid identifica o domínio, mas não inspeciona o conteúdo criptografado. Para demonstrar a ACL por cliente, altere temporariamente `local_clients` em `/etc/squid/squid.conf`, aplique `squid -k reconfigure` e compare o resultado em `pc1` e `pc2`; restaure a lista ao final.

### Teste de cache

Use um recurso HTTP que permita cache. A resposta de `example.org` inclui um prazo de validade; em `pc1`, solicite duas vezes o mesmo URL pelo Squid:

```bash
curl -x http://10.0.1.20:3128 -o /dev/null -sS -w '%{http_code}\n' http://example.org/
curl -x http://10.0.1.20:3128 -o /dev/null -sS -w '%{http_code}\n' http://example.org/
```

No `proxy`, consulte `/var/log/squid/access.log`. A primeira solicitação deve registrar `TCP_MISS`; a repetição deve registrar `TCP_MEM_HIT` ou `TCP_HIT`. Isso mostra que a resposta foi atendida pelo cache. Nem todo site permite cache, e conexões HTTPS em túnel `CONNECT` não são armazenadas como objetos sem inspeção TLS.

### Comparação: firewall e Squid

O firewall de perímetro pode bloquear um endereço IP, mas não identifica de forma confiável o nome do site em cada conexão: domínios podem mudar de IP e um mesmo IP pode hospedar vários domínios. O Squid recebe a solicitação HTTP ou o `CONNECT` e pode aplicar uma ACL ao domínio, além de registrar o usuário/cliente e o resultado. Em HTTPS, sem inspeção TLS, ele decide pelo destino indicado no `CONNECT`, não pelo conteúdo criptografado. As duas camadas resolvem problemas diferentes.

### Resultados observados no laboratório

| Experimento | Resultado |
|---|---|
| `pc1` via Squid para `example.org` | HTTP 200; `TCP_MISS` no Squid |
| `pc1` via Squid para `example.com` | HTTP 403; `TCP_DENIED` no Squid |
| Duas requisições ao mesmo recurso HTTP externo | `TCP_MISS/200` seguida de `TCP_MEM_HIT/200` |
| `pc1` direto para a Internet | Bloqueado pelo firewall |
| `pc1` direto para `web` | Bloqueado; o cliente deve usar o caminho autorizado |

Os registros de execução desta revisão estão em `shared/evidencias/defense-in-depth.txt`.

## 13. Reverse Proxy com NGINX

![Topologia atualizada do laboratório](topologia-defense-in-depth.svg)

O nó `rp` usa `10.0.2.20/24` na DMZ. O `Dockerfile` em `rp/` parte de uma imagem NGINX fixada por digest, instala `iproute2` e disponibiliza o shell esperado pelo Kathara. Construa a imagem local antes de iniciar o laboratório:

```bash
docker build -t firewall-lab/rp-nginx:local ./rp
kathara lstart
```

O startup copia `rp/root/nginx/default.conf` para `/etc/nginx/conf.d/default.conf`, valida a sintaxe com `nginx -t` e inicia o serviço. O NGINX encaminha requisições HTTP para `http://10.0.2.10:80` e preserva os cabeçalhos `Host`, `X-Real-IP`, `X-Forwarded-For` e `X-Forwarded-Proto`.

O `r0` faz DNAT da porta 80 para `10.0.2.20`. O firewall permite a entrada externa somente para `rp`. O acesso de `rp` a `web` ocorre diretamente na rede da DMZ; como os dois nós compartilham a mesma sub-rede, uma regra no firewall não filtraria esse tráfego local. Por isso, `web.startup` aplica uma política local que aceita HTTP somente de `10.0.2.20`.

### Validação do caminho permitido e bloqueios

O acesso pelo host pode ser testado com `curl.exe -I http://localhost:8080/`. Neste ambiente, a porta publicada no host não ficou acessível. A sonda abaixo percorre o DNAT do `r0`, o firewall, o NGINX e o servidor Web pela bridge Docker:

```powershell
$r0Ip = docker inspect (docker ps -q --filter label=name=r0) --format '{{.NetworkSettings.Networks.bridge.IPAddress}}'
docker run --rm --network bridge kathara/base:latest curl -sSI --max-time 10 "http://$r0Ip/"
```

A página inicial deve retornar 200 e `Server: nginx`. `/admin` e `/admin/config` devem retornar 403. Para testar a tentativa direta ao servidor, execute no `r0`:

```bash
curl -I --interface 198.51.100.2 --connect-timeout 3 --max-time 5 http://10.0.2.10/
```

A conexão deve expirar e incrementar o contador de descarte do firewall. Um cliente da LAN também não deve conseguir acessar `web` diretamente; somente `rp` ? autorizado pelo filtro local de `web`.

### Evidências observadas

| requisição | Resultado |
|---|---|
| Internet pelo DNAT do `r0` até `rp` e `web` | HTTP 200, resposta de `web` encaminhada pelo NGINX |
| `r0` diretamente para `10.0.2.10:80` | Timeout; fluxo descartado pelo firewall |
| `pc1` diretamente para `10.0.2.10:80` | Bloqueado pela política do firewall |

## 14. Controles adicionais no NGINX

O reverse proxy implementa dois controles da camada de aplicação:

1. Bloqueia `/admin` e todos os caminhos abaixo dele com HTTP 403, sem encaminhar essas requisições a `web`.
2. Adiciona `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` e `Referrer-Policy: no-referrer`, inclusive nas respostas 403.

Valide pelo host ou pela sonda Docker da seção anterior, com `$r0Ip` definido:

```powershell
docker run --rm --network bridge kathara/base:latest curl -sSI --max-time 10 "http://$r0Ip/"
docker run --rm --network bridge kathara/base:latest curl -sSI --max-time 10 "http://$r0Ip/admin"
docker run --rm --network bridge kathara/base:latest curl -sSI --max-time 10 "http://$r0Ip/admin/config"
```

A página inicial deve retornar 200; `/admin` e `/admin/config`, 403. As três respostas devem conter os cabeçalhos de segurança. Os resultados desta revisão estão registrados em `shared/evidencias/defense-in-depth.txt`.

## 15. Defense in Depth: análise dos cenários

**Se uma regra do firewall permitir HTTP externo por engano:** enquanto a regra encaminhar o tráfego para `rp`, o NGINX ainda bloqueia `/admin` e acrescenta os cabeçalhos de segurança. Se a regra também permitir acesso direto a `web`, esse caminho contorna o NGINX; a política local de `web` ainda limita o acesso a origem `rp`.

**Se `web` for comprometido:** a separação entre DMZ e LAN, o `FORWARD DROP` e a ausência de regras para novas conexões da DMZ para a LAN dificultam o movimento lateral. A política local em `web` restringe conexões HTTP recebidas, mas não deve ser considerada confiável depois do comprometimento do próprio servidor. `rp` e `web` compartilham a sub-rede DMZ, portanto a segmentação não impede ataques entre nós da mesma rede.

Firewall, Squid e NGINX têm papéis complementares: o firewall controla fluxos entre redes; o Squid aplica políticas de saída por cliente e domínio; o NGINX controla requisições HTTP de entrada. Uma camada adicional reduz o impacto de falhas nas outras, mas cada uma tem limites.

## 16. Topologia

![alt text](image.png)

## 17. Como aprendemos (SRL)

Vídeos do YouTube sobre firewall, Forward Proxy, Reverse Proxy, Squid e NGINX 
IAs: ChatGPT, DeepSeek e Claude, a judaram com explicações, comparações entre as ferramentas e ideias para resolver problemas

**Reflexão:** Com a atividade, entendemos que cada camada resolve um problema diferente. O firewall controla o tráfego entre redes, mas não decide por domínio ou caminho HTTP. O Squid controla a navegação de saída por cliente e domínio, mas no HTTPS só consegue ver o destino do `CONNECT`, não o conteúdo criptografado. O NGINX controla as requisições HTTP que passam pelo Reverse Proxy; se alguém acessar `web` por outro caminho, os controles do NGINX não serão aplicados.

Se uma regra do firewall liberar HTTP externo por engano, o NGINX ainda pode bloquear `/admin`. Se `web` for comprometido, o firewall continua limitando novas conexões da DMZ para a LAN. Cada camada ajuda a reduzir o impacto quando outra falha, mas tem seus limites: por exemplo, `rp` e `web` compartilham a DMZ, e um servidor comprometido não pode ser considerado confiável para manter suas próprias regras. Por isso, firewall, Squid e NGINX se complementam e não substituem um ao outro.

Os vídeos e as IAs ajudaram a entender e a encontrar caminhos, mas as respostas precisaram ser verificadas.
