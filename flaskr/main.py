import os
import secrets
import random
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_bcrypt import Bcrypt
from werkzeug.utils import secure_filename
from flask_wtf.csrf import CSRFProtect, CSRFError
from model.db import jb_solucoes_db, jb_bcrypt
from model.user_account import UserAccountModel
from model.person import PersonModel
from model.toolmodel import ToolModel
from model.service import ServiceModel
from model.colaborador import ColaboradorModel
from model.admin import AdminModel
from model.painel import PainelModel
from validacao import somente_numeros, cpf_valido, cnpj_valido
from dotenv import load_dotenv

# Carrega as configurações do arquivo .env
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '.env'))

app = Flask(__name__)

app.config['MYSQL_HOST'] = os.getenv('MYSQL_HOST', 'localhost').strip().strip("'").strip('"')
app.config['MYSQL_USER'] = os.getenv('MYSQL_USER', 'root').strip().strip("'").strip('"')
app.config['MYSQL_PASSWORD'] = os.getenv('MYSQL_PASSWORD', '').strip().strip("'").strip('"')
app.config['MYSQL_DB'] = os.getenv('MYSQL_DB', 'jb_ferramentas').strip().strip("'").strip('"')
app.config['MYSQL_PORT'] = int(os.getenv('MYSQL_PORT', '3306').strip().strip("'").strip('"'))
chave_secreta = os.getenv('SECRET_KEY', '').strip().strip("'").strip('"')

if not chave_secreta or chave_secreta.startswith('troque'):
    print("AVISO: defina SECRET_KEY no arquivo .env. Usando uma chave temporária.")
    chave_secreta = secrets.token_hex(32)
app.config['SECRET_KEY'] = chave_secreta

# Blindagem de Cookies e Sessão (Segurança)

IS_PROD = os.getenv('FLASK_ENV', 'development').lower() == 'production'

app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = IS_PROD

# Limite de Tamanho e Segurança de Uploads
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}

def arquivo_permitido(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Proteção CSRF
csrf = CSRFProtect(app)

# Pasta de uploads global
UPLOAD_FOLDER = os.path.join(app.root_path, 'static', 'uploads', 'equipamentos')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

jb_solucoes_db.init_app(app)
jb_bcrypt = Bcrypt(app)


@app.errorhandler(CSRFError)
def formulario_expirado(erro):
    flash("O formulário expirou. Tente enviar de novo.", "danger")
    return redirect(request.referrer or url_for('login'))


@app.context_processor
def variaveis_dos_menus():
    """Injeta as permissões corretas (definidas no login) em todos os ficheiros HTML."""
    return {
        "pode_ver_painel": session.get('pode_ver_painel', False),
        "pode_ver_gerenciador": session.get('pode_ver_gerenciador', False)
    }


@app.template_filter('moeda')
def formatar_moeda(valor):
    texto = f"{float(valor or 0):,.2f}"
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


@app.template_filter('zap')
def formatar_zap(telefone):
    """Limpa o telefone e adiciona o código 55 do Brasil para o link do WhatsApp"""
    if not telefone:
        return ""
    numeros = ''.join(filter(str.isdigit, str(telefone)))
    return f"55{numeros}" if numeros else ""


# === 1. TELA INICIAL (LANDING PAGE) ===
@app.route("/", methods=['GET'])
def main_page():
    os_busca = request.args.get('os_busca')
    resultado_os = None
    
    if os_busca:
        os_busca = os_busca.strip().upper()
        termo_busca = f"OS-{os_busca}" if not os_busca.startswith("OS-") else os_busca
            
        try:
            cursor = jb_solucoes_db.connection.cursor()
            query = """
                SELECT s.id, s.titulo_servico, s.descricao_servico, s.status_servico, 
                       m.diagnostico, m.foto_equipamento, s.valor_servico 
                FROM servicos s
                LEFT JOIN manutencoes m ON s.id = m.id_servico
                WHERE s.titulo_servico = %s
            """
            cursor.execute(query, (termo_busca,))
            row = cursor.fetchone()
            cursor.close()
            
            if row:
                descricao_completa = row[2]
                equipamento_nome = descricao_completa.split('\n')[0].replace('Equipamento: ', '') if descricao_completa else "Não especificado"

                resultado_os = {
                    "id": row[0],
                    "numero_os": row[1],
                    "equipamento": equipamento_nome,
                    "status": row[3],
                    "diagnostico": row[4],
                    "foto": row[5],
                    "valor": row[6] or 0.00 
                }
        except Exception as e:
            print("Erro na busca da OS:", e)
            resultado_os = None

    ferramentas_db = ToolModel.get_all(limit=3)
    lista_ferramentas = []
    if ferramentas_db:
        for f in ferramentas_db:
            item = ToolModel.montar_item(f[0], f[1], f[2], f[3])
            item['imagem'] = f[6] if len(f) > 6 else None
            lista_ferramentas.append(item)

    return render_template('landing.html', ferramentas=lista_ferramentas, resultado_os=resultado_os, os_busca=os_busca)


# === 2. TELA DE TRANSIÇÃO / DESTAQUES ===
@app.route("/ferramentas")
def ferramentas_page():
    user_code = session.get("user_code")
    primeiro_nome = "Visitante"
    
    if user_code:
        try:
            cursor = jb_solucoes_db.connection.cursor()
            cursor.execute("SELECT nome FROM pessoas WHERE id = %s", (user_code,))
            row = cursor.fetchone()
            cursor.close()
            
            if row and row[0]:
                primeiro_nome = row[0].split()[0]
        except Exception:
            pass
    elif session.get("user_name"):
        nome_sessao = session.get("user_name")
        if "@" in nome_sessao:
            primeiro_nome = nome_sessao.split("@")[0].capitalize()
        else:
            primeiro_nome = nome_sessao.split()[0]

    ferramentas_db = ToolModel.get_all(limit=3)
    lista_ferramentas = []
    if ferramentas_db:
        for f in ferramentas_db:
            item = ToolModel.montar_item(f[0], f[1], f[2], f[3])
            item['imagem'] = f[6] if len(f) > 6 else None
            lista_ferramentas.append(item)

    return render_template('ferramentas.html', ferramentas=lista_ferramentas, usuario_logado=primeiro_nome)


# === 3. CATÁLOGO COMPLETO ===
@app.route('/loja')
def loja_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    ferramentas_db = ToolModel.get_all()
    lista_ferramentas = []
    if ferramentas_db:
        for f in ferramentas_db:
            item = ToolModel.montar_item(f[0], f[1], f[2], f[3])
            item['imagem'] = f[6] if len(f) > 6 else None
            lista_ferramentas.append(item)

    return render_template('loja.html', ferramentas=lista_ferramentas)


# === 4. DETALHES DO PRODUTO ===
@app.route('/detalhe/<int:id>')
def detalhe_produto(id):
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    ferramenta_selecionada = None
    try:
        cursor = jb_solucoes_db.connection.cursor()
        cursor.execute("SELECT * FROM ferramentas WHERE id = %s", (id,))
        colunas = [col[0] for col in cursor.description]
        row = cursor.fetchone()
        cursor.close()

        if row:
            f_db = dict(zip(colunas, row))
            ferramenta_selecionada = ToolModel.montar_item(
                f_db["id"], f_db["marca"], f_db["modelo"], f_db.get("descricao")
            )
            ferramenta_selecionada['imagem'] = f_db.get("imagem")
            ferramenta_selecionada['potencia'] = f_db.get("potencia") or "Consulte"
            ferramenta_selecionada['peso'] = f_db.get("peso") or "Consulte"
            ferramenta_selecionada['velocidade'] = f_db.get("velocidade") or "Consulte"
            ferramenta_selecionada['tipo'] = f_db.get("operacao") or ferramenta_selecionada.get('tipo', 'Ambos')
            
    except Exception as e:
        print("Erro ao buscar detalhes da ferramenta:", e)

    return render_template('detalhes.html', ferramenta=ferramenta_selecionada)


# === 5. PROCESSAMENTO DE LOGIN ===
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        usuario = request.form.get("usuario") or request.form.get("username")
        senha = request.form.get("senha") or request.form.get("password")

        if UserAccountModel.auth(usuario, senha):
            dados_conta = UserAccountModel.get(usuario)

            if dados_conta and "id_person" in dados_conta:
                id_pessoa = dados_conta["id_person"]
                session['user_code'] = id_pessoa
                session['logged_in'] = True
                session['user_name'] = usuario
                
                try:
                    cursor = jb_solucoes_db.connection.cursor()
                    cursor.execute("SELECT perfil, id_filial FROM pessoas WHERE id = %s", (id_pessoa,))
                    resultado = cursor.fetchone()
                    cursor.close()
                    
                    if resultado and resultado[0]:
                        perfil = str(resultado[0]).strip().lower()
                        if perfil == 'administrador':
                            perfil = 'admin'
                            
                        session['user_perfil'] = perfil 
                        session['id_filial'] = resultado[1]
                        
                        if perfil in ['colaborador', 'admin', 'gerente']:
                            session['pode_ver_gerenciador'] = True
                            session['pode_ver_painel'] = True
                        else:
                            session['pode_ver_gerenciador'] = False
                            session['pode_ver_painel'] = False
                    else:
                        session['user_perfil'] = 'cliente'
                        session['id_filial'] = None
                        session['pode_ver_gerenciador'] = False
                        session['pode_ver_painel'] = False
                        
                except Exception as e:
                    print("Erro SQL no Login:", e)
                    session['user_perfil'] = 'cliente'
                    session['id_filial'] = None
                    session['pode_ver_gerenciador'] = False
                    session['pode_ver_painel'] = False

                flash("Login realizado com sucesso!", "success")
                return redirect(url_for('main_page'))

        flash("Usuário ou senha incorretos.", "danger")
        return render_template('index.html')

    return render_template('index.html')


# === 6. RECUPERAÇÃO DE SENHA ===
@app.route("/esqueci_senha", methods=["GET", "POST"])
def esqueci_senha():
    if request.method == "POST":
        codigo = somente_numeros(request.form.get("cpf_cnpj"))
        email = request.form.get("email", "").strip()
        
        try:
            cursor = jb_solucoes_db.connection.cursor()
            cursor.execute("""
                SELECT u.id FROM usuarios u
                JOIN pessoas p ON u.id_pessoa = p.id
                WHERE p.codigo = %s AND p.email = %s
            """, (codigo, email))
            resultado = cursor.fetchone()
            
            if resultado:
                id_usuario = resultado[0]
                senha_temporaria = "Jb@123456"
                senha_hash = jb_bcrypt.generate_password_hash(senha_temporaria).decode("utf-8")
                
                cursor.execute("UPDATE usuarios SET senha = %s WHERE id = %s", (senha_hash, id_usuario))
                jb_solucoes_db.connection.commit()
                
                flash("Senha redefinida com sucesso! A sua nova senha temporária é: Jb@123456 (Altere no perfil após login).", "success")
                return redirect(url_for('login'))
            else:
                flash("CPF/CNPJ ou e-mail não encontrados no sistema.", "danger")
                
            cursor.close()
        except Exception as e:
            print("Erro na recuperação de senha:", e)
            flash("Erro ao processar a solicitação.", "danger")
            
    return render_template("esqueci_senha.html")


# === 7. PERFIL ===
@app.route('/perfil', methods=['GET', 'POST'])
def perfil_page():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    user_code = session.get('user_code')
    status = None
    if request.method == "POST":
        nome = (request.form.get('nome') or '').strip()
        email = (request.form.get('email') or '').strip()
        telefone = (request.form.get('telefone') or '').strip()
        endereco = (request.form.get('endereco') or '').strip()

        if not nome or not email:
            flash("Nome e e-mail são obrigatórios.", "danger")
        elif PersonModel.update(user_code, name=nome, address=endereco, email=email, phone_number=telefone):
            nova_senha = request.form.get('nova_senha')
            if nova_senha:
                senha_hash = jb_bcrypt.generate_password_hash(nova_senha).decode("utf-8")
                try:
                    cursor = jb_solucoes_db.connection.cursor()
                    cursor.execute("UPDATE usuarios SET senha = %s WHERE id_pessoa = %s", (senha_hash, user_code))
                    jb_solucoes_db.connection.commit()
                    cursor.close()
                    flash("Dados e senha atualizados com sucesso!", "success")
                except Exception as e:
                    print("Erro ao atualizar senha:", e)
                    flash("Dados atualizados, mas houve um erro ao mudar a senha.", "warning")
            else:
                flash("Dados atualizados com sucesso!", "success")
        else:
            flash("Não foi possível salvar os dados. Tente novamente.", "danger")
        return redirect(url_for('perfil_page'))

    try:
        cursor = jb_solucoes_db.connection.cursor()
        cursor.execute("SELECT * FROM pessoas WHERE id = %s", (user_code,))
        colunas = [col[0] for col in cursor.description]
        row = cursor.fetchone()
        cursor.close()
        user_infos = dict(zip(colunas, row)) if row else None
    except Exception:
        user_infos = PersonModel.get(user_code)

    if user_infos is None:
        flash("Erro ao carregar os dados.", "danger")
        return redirect(url_for('loja_page'))

    historico_servicos = ServiceModel.get_user_history(user_code)
    return render_template('perfil.html', user_infos=user_infos, status=status, historico=historico_servicos)


# === 8. CADASTRO ===
@app.route("/register", methods=['GET', 'POST'])
def register():
    if request.method == "GET":
        return render_template('register.html')
        
    if request.method == "POST":
        name = (request.form.get('nome') or '').strip()
        user_type_raw = request.form.get('tipo_pessoa') or request.form.get('tipo')
        user_type = 'pj' if user_type_raw in ('juridica', 'pj') else 'pf'
        
        code = somente_numeros(request.form.get('cpf_cnpj') or request.form.get('code'))
        address = (request.form.get('endereco') or '').strip()
        email = (request.form.get('email') or '').strip()
        phone_number = (request.form.get('telefone') or '').strip()
        user = (request.form.get('username') or request.form.get('usuario') or '').strip()
        password = request.form.get('password') or request.form.get('senha') or ''

        if not all([name, code, address, email, phone_number, user, password]):
            flash("Preencha todos os campos.", "danger")
            return render_template('register.html')

        documento_ok = cnpj_valido(code) if user_type == 'pj' else cpf_valido(code)
        if not documento_ok:
            flash("CPF/CNPJ inválido.", "danger")
            return render_template('register.html')

        if UserAccountModel.get(user) is not None:
            flash("Este nome de usuário já está em uso.", "danger")
            return render_template('register.html')

        try:
            cursor = jb_solucoes_db.connection.cursor()
            
            cursor.execute("SELECT id FROM pessoas WHERE codigo = %s", (code,))
            pessoa = cursor.fetchone()
            
            if pessoa:
                id_pessoa = pessoa[0]
                cursor.execute("SELECT id FROM usuarios WHERE id_pessoa = %s", (id_pessoa,))
                if cursor.fetchone():
                    flash("Este CPF/CNPJ já possui uma conta de acesso completa.", "danger")
                    return render_template('register.html')
                else:
                    cursor.execute("""
                        UPDATE pessoas SET nome = %s, endereco = %s, email = %s, telefone = %s
                        WHERE id = %s
                    """, (name, address, email, phone_number, id_pessoa))
            else:
                cursor.execute("""
                    INSERT INTO pessoas (nome, tipo, endereco, email, telefone, codigo)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (name, user_type, address, email, phone_number, code))
                id_pessoa = cursor.lastrowid

            hashed_password = jb_bcrypt.generate_password_hash(password).decode("utf-8")
            cursor.execute("""
                INSERT INTO usuarios (nome_usuario, senha, id_pessoa, id_perfil, ativo)
                VALUES (%s, %s, %s, 1, 1)
            """, (user, hashed_password, id_pessoa))
            
            jb_solucoes_db.connection.commit()
            cursor.close()
            
            flash("Conta criada com sucesso! Faça login para ver as suas OS.", "success")
            return redirect(url_for('login'))
            
        except Exception as e:
            print("Erro no cadastro:", e)
            flash("Erro ao processar o cadastro.", "danger")
            return render_template('register.html')


# === 9. LOGOUT ===
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('main_page'))


# === 10. MANUTENÇÃO (CLIENTE) ===
@app.route('/manutencao', methods=['GET', 'POST'])
def manutencao_page():
    if not session.get('logged_in'):
        flash("Por favor, faça login ou cadastre-se para solicitar uma manutenção.", "warning")
        return redirect(url_for('login'))

    if request.method == 'POST':
        description = request.form.get('descricao')
        tool_details = request.form.get('detalhes_equipamento')
        user_id = session.get('user_code')
        sucesso, mensagem = ServiceModel.create_maintenance(user_id, description, tool_details)
        if sucesso:
            flash(mensagem, "success")
        else:
            flash(mensagem, "danger")
        return redirect(url_for('perfil_page'))

    return render_template('manutencao.html')


# === 11. ALUGUEL ===
@app.route('/alugar/<int:ferramenta_id>', methods=['POST'])
def alugar_ferramenta(ferramenta_id):
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    user_id = session.get('user_code')
    ferramenta = ToolModel.get_by_id(ferramenta_id)
    if not ferramenta:
        flash("Ferramenta não encontrada.", "danger")
        return redirect(url_for('loja_page'))

    try:
        dias = max(1, min(30, int(request.form.get('dias_aluguel', 1))))
    except ValueError:
        dias = 1

    diaria = ToolModel.montar_item(ferramenta["id"], ferramenta["marca"], ferramenta["modelo"])["preco"]
    valor_total = round(diaria * dias, 2)
    sucesso, mensagem = ServiceModel.create_rental(user_id, ferramenta_id, dias, valor_total)
    
    if sucesso:
        flash(mensagem, "success")
    else:
        flash(mensagem, "danger")
    return redirect(url_for('perfil_page'))


# === 12. COMPRA ===
@app.route('/comprar/<int:ferramenta_id>', methods=['POST'])
def comprar_ferramenta(ferramenta_id):
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    user_id = session.get('user_code')
    ferramenta = ToolModel.get_by_id(ferramenta_id)
    if not ferramenta:
        flash("Ferramenta não encontrada.", "danger")
        return redirect(url_for('loja_page'))

    valor_total = ToolModel.montar_item(ferramenta["id"], ferramenta["marca"], ferramenta["modelo"])["preco"]
    sucesso, mensagem = ServiceModel.create_purchase(user_id, ferramenta_id, valor_total)
    
    if sucesso:
        flash(mensagem, "success")
    else:
        flash(mensagem, "danger")
    return redirect(url_for('perfil_page'))


# === 13. DASHBOARD / GERENCIADOR ===
@app.route('/colaborador/dashboard')
def colaborador_dashboard():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador', 'gerente']:
        flash("Acesso restrito à equipa interna e administradores.", "danger")
        return redirect(url_for('login'))
        
    return render_template('gerenciador.html')


# === 14. PAINEL DE PEDIDOS / GRÁFICOS ===
@app.route('/colaborador/painel')
def painel_colaborador():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador', 'gerente']:
        flash("Acesso restrito à equipa interna e administradores.", "danger")
        return redirect(url_for('login'))
        
    servicos_pendentes = ColaboradorModel.get_servicos_pendentes()
    return render_template('pedidos.html', servicos=servicos_pendentes)


# === 15. CRIAR ORDEM DE SERVIÇO ===
@app.route("/colaborador/criar_os", methods=["GET", "POST"])
def criar_os():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))

    cursor = jb_solucoes_db.connection.cursor()
    perfil = session.get('user_perfil')
    id_filial_colab = session.get('id_filial')

    if request.method == "POST":
        try:
            cliente = request.form.get("cliente")
            telefone = request.form.get("telefone")
            equipamento = request.form.get("equipamento")
            num_serie = request.form.get("num_serie", "N/A")
            defeito = request.form.get("defeito")
            
            numero_os = f"OS-{random.randint(10000, 99999)}"
            id_colaborador = session.get('user_code', 1) 
            
            caminho_foto_banco = None
            fotos = request.files.getlist('fotos_os')
            
            if fotos and fotos[0].filename != '':
                foto = fotos[0]
                
                if not arquivo_permitido(foto.filename):
                    flash("Formato de imagem não permitido. Use PNG, JPG ou WEBP.", "danger")
                    return redirect(url_for('criar_os'))

                pasta_uploads = app.config['UPLOAD_FOLDER']
                nome_seguro = secure_filename(foto.filename)
                nome_arquivo = f"{numero_os}_{nome_seguro}"
                
                caminho_salvar = os.path.join(pasta_uploads, nome_arquivo)
                foto.save(caminho_salvar)
                
                caminho_foto_banco = f"uploads/equipamentos/{nome_arquivo}"
            
            cursor.execute("SELECT id FROM pessoas WHERE telefone = %s OR nome = %s LIMIT 1", (telefone, cliente))
            pessoa_resultado = cursor.fetchone()
            
            if pessoa_resultado:
                id_cliente = pessoa_resultado[0]
            else:
                cursor.execute("""
                    INSERT INTO pessoas (nome, tipo, endereco, email, telefone, id_filial) 
                    VALUES (%s, 'pf', 'Não informado', 'nao@informado.com', %s, %s)
                """, (cliente, telefone, id_filial_colab or 1))
                id_cliente = cursor.lastrowid
                
            descricao_completa = f"Equipamento: {equipamento} (Série: {num_serie})\nDefeito Relatado: {defeito}"
            
            cursor.execute("""
                INSERT INTO servicos (servico_solicitado, titulo_servico, descricao_servico, status_servico, id_pessoa_solicitante, id_pessoa_abertura, id_filial) 
                VALUES ('manutencao', %s, %s, 'Aberto', %s, %s, %s)
            """, (numero_os, descricao_completa, id_cliente, id_colaborador, id_filial_colab))
            id_servico = cursor.lastrowid
            
            cursor.execute("""
                INSERT INTO manutencoes (diagnostico, garantia, foto_equipamento, id_servico) 
                VALUES ('Aguardando avaliação técnica', 0, %s, %s)
            """, (caminho_foto_banco, id_servico))
            id_manutencao = cursor.lastrowid
            
            # Integração com as peças de estoque
            pecas_ids = request.form.getlist('pecas_id[]')
            pecas_qtds = request.form.getlist('pecas_qtd[]')
            valor_total = request.form.get('valor_servico', '0.00')

            if pecas_ids and pecas_qtds:
                for idx, id_estoque_peca in enumerate(pecas_ids):
                    qtd_usada = int(pecas_qtds[idx])
                    
                    cursor.execute("""
                        INSERT INTO manutencao_pecas (quantidade, id_manutencao, id_estoque_peca)
                        VALUES (%s, %s, %s)
                    """, (qtd_usada, id_manutencao, id_estoque_peca))
                    
                    cursor.execute("""
                        UPDATE estoque_pecas 
                        SET quantidade_atual = quantidade_atual - %s 
                        WHERE id = %s
                    """, (qtd_usada, id_estoque_peca))
                    
            cursor.execute("""
                UPDATE servicos 
                SET valor_servico = %s 
                WHERE id = %s
            """, (valor_total, id_servico))

            jb_solucoes_db.connection.commit()
            cursor.close()
            
            return render_template('criar_os.html', sucesso=True, numero_os=numero_os)
            
        except Exception as e:
            erro_msg = f"Erro no sistema: {str(e)}"
            print(erro_msg)
            flash(erro_msg, "danger")
            return redirect(url_for('criar_os'))

    # Separa clientes por unidade conforme o login
    if perfil in ['admin', 'administrador'] or id_filial_colab is None:
        cursor.execute("SELECT id, nome, telefone, codigo FROM pessoas ORDER BY nome ASC")
    else:
        cursor.execute("SELECT id, nome, telefone, codigo FROM pessoas WHERE id_filial = %s ORDER BY nome ASC", (id_filial_colab,))
    clientes = cursor.fetchall()
    
    # Busca o estoque de peças da filial logada
    id_filial_estoque = id_filial_colab or 1
    cursor.execute("""
        SELECT ep.id, p.nome, p.preco_venda 
        FROM estoque_pecas ep
        JOIN pecas p ON ep.id_peca = p.id
        WHERE ep.id_filial = %s
        ORDER BY p.nome ASC
    """, (id_filial_estoque,))
    pecas_estoque = cursor.fetchall()
    
    cursor.close()
    
    return render_template('criar_os.html', clientes=clientes, pecas_estoque=pecas_estoque)


# === 16. IMPRESSÃO DE ETIQUETA TÉRMICA DA OS ===
@app.route("/colaborador/etiqueta/<numero_os>")
def imprimir_etiqueta(numero_os):
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))

    try:
        cursor = jb_solucoes_db.connection.cursor()
        cursor.execute("""
            SELECT s.titulo_servico, p.nome, s.descricao_servico, DATE_FORMAT(s.data_abertura, '%%d/%%m/%%Y')
            FROM servicos s
            JOIN pessoas p ON s.id_pessoa_solicitante = p.id
            WHERE s.titulo_servico = %s
        """, (numero_os,))
        os_data = cursor.fetchone()
        cursor.close()

        if os_data:
            descricao_bruta = os_data[2]
            equipamento = descricao_bruta.split('\n')[0].replace('Equipamento: ', '') if descricao_bruta else "N/A"
            
            dados_etiqueta = {
                "os": os_data[0],
                "cliente": os_data[1].split()[0],
                "equipamento": equipamento[:30],
                "data": os_data[3]
            }
            return render_template('etiqueta_os.html', dados=dados_etiqueta)
        else:
            return "Ordem de Serviço não encontrada", 404
            
    except Exception as e:
        print("Erro ao gerar etiqueta:", e)
        return "Erro interno ao gerar etiqueta", 500


# === 17. ATUALIZAR ORÇAMENTO ===
@app.route('/colaborador/orcamento/<int:id_servico>', methods=['POST'])
def atualizar_orcamento(id_servico):
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))
        
    id_colaborador = session.get('user_code')
    valor = request.form.get('valor_servico')
    status = request.form.get('status_servico')
    detalhes_dano = request.form.get('detalhes_dano')
    imagem = request.files.get('imagem_dano')
    caminho_relativo = None
    
    if imagem and imagem.filename != '':
        if not arquivo_permitido(imagem.filename):
            flash("Formato de imagem não permitido.", "danger")
            return redirect(url_for('painel_colaborador'))

        nome_arquivo = secure_filename(imagem.filename)
        nome_final = f"manutencao_dano_{id_servico}_{nome_arquivo}"
        caminho_salvar = os.path.join(app.config['UPLOAD_FOLDER'], nome_final)
        imagem.save(caminho_salvar)
        caminho_relativo = f"uploads/equipamentos/{nome_final}"
        
    sucesso, mensagem = ColaboradorModel.atualizar_orcamento(
        id_servico, id_colaborador, valor, status, caminho_relativo, detalhes_dano
    )
    if sucesso:
        flash(mensagem, "success")
    else:
        flash(mensagem, "danger")
    return redirect(url_for('painel_colaborador'))


# === 18. CLIENTE RESPONDE ORÇAMENTO ===
@app.route('/cliente/orcamento/<int:id_servico>/<resposta>', methods=['POST'])
def responder_orcamento(id_servico, resposta):
    if not session.get('logged_in'):
        flash("Para aprovar ou recusar este orçamento com segurança, por favor acesse a sua conta ou faça um cadastro rápido.", "warning")
        return redirect(url_for('login'))
        
    novo_status = 'Orçamento Aprovado' if resposta == 'aprovado' else 'Orçamento Recusado'
    numero_os = None
    
    try:
        cursor = jb_solucoes_db.connection.cursor()
        
        cursor.execute("""
            UPDATE servicos 
            SET status_servico = %s 
            WHERE id = %s
        """, (novo_status, id_servico))
        
        cursor.execute("SELECT titulo_servico FROM servicos WHERE id = %s", (id_servico,))
        row = cursor.fetchone()
        if row:
            numero_os = row[0].replace('OS-', '')
            
        jb_solucoes_db.connection.commit()
        cursor.close()
        
        flash(f"Orçamento {resposta.upper()} com sucesso!", "success")
    except Exception as e:
        print("Erro ao responder orçamento:", e)
        flash("Ocorreu um erro ao processar a resposta.", "danger")
        
    if numero_os:
        return redirect(url_for('main_page', os_busca=numero_os))
        
    return redirect(url_for('main_page'))


# === 19. GERENCIAR FERRAMENTAS E EQUIPA (ADMIN E COLABORADOR) ===
@app.route('/admin/ferramentas', methods=['GET', 'POST'])
def gerenciar_ferramentas():
    perfil = session.get('user_perfil')
    if not session.get('logged_in') or perfil not in ['admin', 'administrador', 'colaborador']:
        flash("Acesso restrito. Apenas a equipa interna tem permissão.", "danger")
        return redirect(url_for('main_page'))
        
    if request.method == 'POST':
        marca = request.form.get('marca')
        modelo = request.form.get('modelo')
        descricao = request.form.get('descricao')
        id_tipo = request.form.get('tipo_ferramenta')
        operacao = request.form.get('operacao')
        
        potencia = request.form.get('potencia', 'Consulte')
        peso = request.form.get('peso', 'Consulte')
        velocidade = request.form.get('velocidade', 'Consulte')
        
        foto = request.files.get('foto_ferramenta')
        caminho_foto = None
        
        if foto and foto.filename != '':
            if not arquivo_permitido(foto.filename):
                flash("Formato não permitido. Use apenas imagens (PNG, JPG, WEBP).", "danger")
                return redirect(url_for('gerenciar_ferramentas'))

            nome_seguro = secure_filename(foto.filename)
            nome_final = f"ferramenta_{secrets.token_hex(4)}_{nome_seguro}"
            caminho_salvar = os.path.join(app.config['UPLOAD_FOLDER'], nome_final)
            foto.save(caminho_salvar)
            
            caminho_foto = f"static/uploads/equipamentos/{nome_final}"
        
        try:
            cursor = jb_solucoes_db.connection.cursor()
            cursor.execute("""
                INSERT INTO ferramentas (marca, modelo, descricao, id_ferramenta_tipo, operacao, imagem, potencia, peso, velocidade) 
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (marca, modelo, descricao, id_tipo, operacao, caminho_foto, potencia, peso, velocidade))
            jb_solucoes_db.connection.commit()
            cursor.close()
            flash("Ferramenta cadastrada com sucesso no catálogo!", "success")
        except Exception as e:
            print("Erro ao salvar ferramenta:", e)
            flash("Erro ao registar a ferramenta na base de dados.", "danger")
            
        return redirect(url_for('gerenciar_ferramentas'))
        
    tipos = ToolModel.get_tipos()
    todas_ferramentas = ToolModel.get_all()
    filiais = AdminModel.get_filiais()
    
    try:
        cursor = jb_solucoes_db.connection.cursor()
        
        # 1. Busca equipa ativa (inclui p.id e p.id_filial para alteração de unidade)
        cursor.execute("""
            SELECT u.nome_usuario, p.nome, p.codigo, p.perfil, p.telefone, p.id, p.id_filial
            FROM usuarios u
            JOIN pessoas p ON u.id_pessoa = p.id
            WHERE p.perfil IN ('colaborador', 'admin', 'administrador')
            ORDER BY p.nome ASC
        """)
        equipe = cursor.fetchall()
        
        # 2. Busca clientes que já têm conta de login (para promover)
        cursor.execute("""
            SELECT p.id, p.nome, p.codigo
            FROM pessoas p
            JOIN usuarios u ON p.id = u.id_pessoa
            WHERE p.perfil NOT IN ('colaborador', 'admin', 'administrador') 
               OR p.perfil IS NULL
            ORDER BY p.nome ASC
        """)
        clientes_promover = cursor.fetchall()
        
        cursor.close()
    except Exception as e:
        print("Erro ao buscar equipa:", e)
        equipe = []
        clientes_promover = []

    return render_template('painel_ferramentas.html', tipos=tipos, ferramentas=todas_ferramentas, filiais=filiais, equipe=equipe, clientes_promover=clientes_promover)


# === 20. CADASTRAR OU PROMOVER CONTA DA EQUIPA (ADMIN) ===
@app.route('/admin/equipe', methods=['POST'])
def cadastrar_equipe():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador']:
        flash("Acesso negado. Apenas administradores podem gerir a equipa.", "danger")
        return redirect(url_for('gerenciar_ferramentas'))

    tipo_acao = request.form.get('tipo_acao', 'novo')
    nivel = request.form.get('nivel')
    id_filial_raw = request.form.get('id_filial')
    id_filial = int(id_filial_raw) if id_filial_raw else None

    try:
        cursor = jb_solucoes_db.connection.cursor()

        if tipo_acao == 'existente':
            id_pessoa = request.form.get('id_pessoa')
            id_perfil = 3 if nivel == 'admin' else 2
            
            cursor.execute("UPDATE pessoas SET perfil = %s, id_filial = %s WHERE id = %s", (nivel, id_filial, id_pessoa))
            cursor.execute("UPDATE usuarios SET id_perfil = %s WHERE id_pessoa = %s", (id_perfil, id_pessoa))
            
            jb_solucoes_db.connection.commit()
            flash("Cliente promovido à equipa com sucesso!", "success")
            
        else:
            nome = request.form.get('nome')
            cpf = somente_numeros(request.form.get('cpf'))
            email = request.form.get('email')
            telefone = request.form.get('telefone')
            usuario = request.form.get('usuario')
            senha = request.form.get('senha')

            cursor.execute("SELECT id FROM pessoas WHERE codigo = %s", (cpf,))
            if cursor.fetchone():
                flash("Já existe uma pessoa cadastrada com este CPF/CNPJ.", "danger")
                return redirect(url_for('gerenciar_ferramentas'))
                
            cursor.execute("SELECT id FROM usuarios WHERE nome_usuario = %s", (usuario,))
            if cursor.fetchone():
                flash("Este nome de login já está a ser utilizado por outro membro.", "danger")
                return redirect(url_for('gerenciar_ferramentas'))

            cursor.execute("""
                INSERT INTO pessoas (nome, tipo, codigo, email, telefone, endereco, perfil, id_filial)
                VALUES (%s, 'pf', %s, %s, %s, 'Sede JB Ferramentas', %s, %s)
            """, (nome, cpf, email, telefone, nivel, id_filial))
            id_pessoa = cursor.lastrowid

            senha_hash = jb_bcrypt.generate_password_hash(senha).decode('utf-8')
            id_perfil = 3 if nivel == 'admin' else 2
            
            cursor.execute("""
                INSERT INTO usuarios (nome_usuario, senha, id_pessoa, id_perfil, ativo)
                VALUES (%s, %s, %s, %s, 1)
            """, (usuario, senha_hash, id_pessoa, id_perfil))

            jb_solucoes_db.connection.commit()
            flash(f"Conta de {nivel.capitalize()} criada com sucesso para {nome.split()[0]}!", "success")

        cursor.close()
        
    except Exception as e:
        print("Erro ao gerir membro da equipa:", e)
        flash("Ocorreu um erro ao registar a conta na base de dados.", "danger")

    return redirect(url_for('gerenciar_ferramentas'))


# === 21. CADASTRAR TIPO DE FERRAMENTA (VIA PAINEL) ===
@app.route('/admin/tipos/rapido', methods=['POST'])
def admin_tipos_rapido():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador']:
        flash("Acesso restrito a administradores.", "danger")
        return redirect(url_for('login'))
        
    tipo_nome = request.form.get('tipo_nome')
    try:
        cursor = jb_solucoes_db.connection.cursor()
        cursor.execute("INSERT INTO ferramenta_tipos (tipo) VALUES (%s)", (tipo_nome,))
        jb_solucoes_db.connection.commit()
        cursor.close()
        flash(f"Tipo '{tipo_nome}' adicionado com sucesso!", "success")
    except Exception as e:
        print("Erro ao cadastrar tipo:", e)
        flash("Erro ao salvar. Verifique se este tipo já existe.", "danger")
        
    return redirect(url_for('gerenciar_ferramentas'))


# === 22. CADASTRAR FILIAL (VIA PAINEL) ===
@app.route('/admin/filial/rapido', methods=['POST'])
def admin_filial_rapido():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador']:
        flash("Acesso restrito a administradores.", "danger")
        return redirect(url_for('login'))
        
    codigo = request.form.get('codigo_filial')
    nome = request.form.get('nome')
    endereco = request.form.get('endereco')
    
    sucesso, msg = AdminModel.create_filial(codigo, nome, endereco)
    if sucesso:
        flash(msg, "success")
    else:
        flash(msg, "danger")
        
    return redirect(url_for('gerenciar_ferramentas'))


# === 23. ADICIONAR PEÇAS AO ORÇAMENTO ===
@app.route('/colaborador/orcamento/<int:id_servico>/peca', methods=['POST'])
def adicionar_peca_orcamento(id_servico):
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))
        
    id_estoque_peca = request.form.get('id_estoque_peca')
    quantidade = request.form.get('quantidade', 1)
    sucesso, mensagem = ColaboradorModel.adicionar_peca_manutencao(id_servico, id_estoque_peca, quantidade)
    
    if sucesso:
        flash(mensagem, "success")
    else:
        flash(mensagem, "danger")
    return redirect(url_for('painel_colaborador'))


# === 24. CAIXA ===
@app.route('/colaborador/financeiro')
def relatorio_caixa():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador', 'gerente']:
        flash("Acesso não autorizado.", "danger")
        return redirect(url_for('login'))
        
    dados_caixa = ColaboradorModel.get_relatorio_caixa()
    return render_template('caixa.html', caixa=dados_caixa)


# === 25. PERFIS ===
@app.route('/admin/perfis', methods=['GET', 'POST'])
def admin_perfis():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador']:
        flash("Acesso restrito apenas a administradores.", "danger")
        return redirect(url_for('main_page'))
        
    if request.method == 'POST':
        perfil = request.form.get('perfil')
        descricao = request.form.get('descricao')
        sucesso, msg = AdminModel.create_perfil(perfil, descricao)
        flash(msg, "success" if sucesso else "danger")
        return redirect(url_for('admin_perfis'))
        
    perfis = AdminModel.get_perfis()
    return render_template('admin_perfis.html', perfis=perfis)


# === 26. FILIAIS ===
@app.route('/admin/filiais', methods=['GET', 'POST'])
def admin_filiais():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador']:
        flash("Acesso restrito apenas a administradores.", "danger")
        return redirect(url_for('main_page'))
        
    if request.method == 'POST':
        codigo = request.form.get('codigo_filial')
        nome = request.form.get('nome')
        endereco = request.form.get('endereco')
        sucesso, msg = AdminModel.create_filial(codigo, nome, endereco)
        flash(msg, "success" if sucesso else "danger")
        return redirect(url_for('admin_filiais'))
        
    filiais = AdminModel.get_filiais()
    return render_template('admin_filiais.html', filiais=filiais)


# === 27. UNIDADES (COM QUANTIDADE EM LOTE) ===
@app.route('/admin/unidades', methods=['POST'])
def admin_unidades():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        flash("Acesso não autorizado.", "danger")
        return redirect(url_for('main_page'))
        
    numero_serie_base = request.form.get('numero_serie')
    id_ferramenta = request.form.get('id_ferramenta')
    id_filial = request.form.get('id_filial')
    quantidade = int(request.form.get('quantidade', 1))
    
    sucesso_total = True
    msg_final = ""
    
    for i in range(quantidade):
        if quantidade > 1 and numero_serie_base:
            numero_serie = f"{numero_serie_base}-{i+1}"
        else:
            numero_serie = numero_serie_base
            
        sucesso, msg = AdminModel.create_unidade_ferramenta(numero_serie, id_ferramenta, id_filial)
        if not sucesso:
            sucesso_total = False
            msg_final = msg
            break
            
    if sucesso_total:
        flash(f"{quantidade} unidade(s) lançada(s) com sucesso no estoque!", "success")
    else:
        flash(f"Erro ao lançar algumas unidades: {msg_final}", "danger")
        
    return redirect(url_for('gerenciar_ferramentas'))


# === 28. PAINEL COM GRÁFICOS ===
@app.route('/colaborador/graficos')
def painel_graficos():
    if not session.get('logged_in') or not session.get('pode_ver_painel'):
        flash("Você não tem permissão para ver o painel.", "danger")
        return redirect(url_for('ferramentas_page'))
        
    dados = PainelModel.get_resumo_mensal()
    return render_template('painel_graficos.html', dados=dados)


# === 29. TELA DE ORÇAMENTOS E MANUTENÇÕES ===
@app.route("/colaborador/orcamentos")
def orcamentos_page():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))
        
    id_filial = session.get('id_filial')
    
    try:
        cursor = jb_solucoes_db.connection.cursor()
        query = """
            SELECT s.id, s.titulo_servico, p.nome, s.descricao_servico, s.data_abertura, s.status_servico, s.valor_servico, p.telefone
            FROM servicos s
            JOIN pessoas p ON s.id_pessoa_solicitante = p.id
            WHERE s.servico_solicitado = 'manutencao' 
              AND s.status_servico NOT IN ('Cancelado', 'Entregue')
              AND (s.id_filial = %s OR %s IS NULL) 
            ORDER BY s.data_abertura DESC
        """
        cursor.execute(query, (id_filial, id_filial))
        orcamentos_pendentes = cursor.fetchall()
        cursor.close()
    except Exception as e:
        print("Erro ao buscar orçamentos:", e)
        orcamentos_pendentes = []
        
    return render_template('orcamentos.html', orcamentos=orcamentos_pendentes)


# === 30. MUDAR STATUS DA OS VIA DROPDOWN ===
@app.route('/colaborador/atualizar_status_os/<int:id_servico>', methods=['POST'])
def atualizar_status_os(id_servico):
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))
    
    novo_status = request.form.get('novo_status')
    try:
        cursor = jb_solucoes_db.connection.cursor()
        cursor.execute("UPDATE servicos SET status_servico = %s WHERE id = %s", (novo_status, id_servico))
        jb_solucoes_db.connection.commit()
        cursor.close()
        flash(f"Status da OS atualizado para '{novo_status}'!", "success")
    except Exception as e:
        print("Erro ao atualizar status:", e)
        flash("Erro ao atualizar o status.", "danger")
        
    return redirect(url_for('orcamentos_page'))


# === 31. TELA GERAL DE SERVIÇOS ===
@app.route("/colaborador/servicos")
def servicos_page():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))
        
    id_filial = session.get('id_filial')
    
    try:
        cursor = jb_solucoes_db.connection.cursor()
        query = """
            SELECT s.id, s.titulo_servico, p.nome, s.servico_solicitado, s.status_servico, DATE_FORMAT(s.data_abertura, '%%d/%%m/%%Y %%H:%%i'), s.descricao_servico, s.valor_servico, p.telefone
            FROM servicos s
            JOIN pessoas p ON s.id_pessoa_solicitante = p.id
            WHERE (s.id_filial = %s OR %s IS NULL)
            ORDER BY s.data_abertura DESC
        """
        cursor.execute(query, (id_filial, id_filial))
        lista_servicos = cursor.fetchall()
        cursor.close()
    except Exception as e:
        print("Erro ao buscar serviços:", e)
        lista_servicos = []
        
    return render_template('servicos.html', servicos=lista_servicos)


# === 32. TELA DE CLIENTES (COLABORADOR) ===
@app.route("/colaborador/clientes", methods=["GET", "POST"])
def gerenciar_clientes():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))
        
    cursor = jb_solucoes_db.connection.cursor()
    perfil = session.get('user_perfil')
    id_filial = session.get('id_filial')
    
    if request.method == "POST":
        nome = request.form.get("nome")
        telefone = request.form.get("telefone")
        codigo = somente_numeros(request.form.get("codigo"))
        filial_cadastro = request.form.get("id_filial") or id_filial or 1
        
        try:
            cursor.execute("SELECT id FROM pessoas WHERE codigo = %s", (codigo,))
            if cursor.fetchone():
                flash("Um cliente com este CPF/CNPJ já existe no sistema.", "warning")
            else:
                cursor.execute("""
                    INSERT INTO pessoas (nome, tipo, endereco, email, telefone, codigo, id_filial) 
                    VALUES (%s, 'pf', 'Não informado', 'nao@informado.com', %s, %s, %s)
                """, (nome, telefone, codigo, filial_cadastro))
                jb_solucoes_db.connection.commit()
                flash("Cliente pré-cadastrado com sucesso!", "success")
        except Exception as e:
            print("Erro ao criar cliente:", e)
            flash("Erro ao cadastrar cliente.", "danger")
            
        return redirect(url_for('gerenciar_clientes'))
    
    # Admin vê todos os clientes; colaborador vê apenas os da sua unidade
    if perfil in ['admin', 'administrador'] or id_filial is None:
        cursor.execute("""
            SELECT p.id, p.nome, p.codigo, p.telefone, p.email,
                   (SELECT COUNT(*) FROM servicos WHERE id_pessoa_solicitante = p.id) as total_os,
                   (SELECT COUNT(*) FROM usuarios WHERE id_pessoa = p.id) as tem_conta,
                   COALESCE(f.nome, 'Sem unidade') as nome_filial,
                   p.id_filial
            FROM pessoas p
            LEFT JOIN filiais f ON p.id_filial = f.id
            ORDER BY p.nome ASC
        """)
    else:
        cursor.execute("""
            SELECT p.id, p.nome, p.codigo, p.telefone, p.email,
                   (SELECT COUNT(*) FROM servicos WHERE id_pessoa_solicitante = p.id) as total_os,
                   (SELECT COUNT(*) FROM usuarios WHERE id_pessoa = p.id) as tem_conta,
                   COALESCE(f.nome, 'Sem unidade') as nome_filial,
                   p.id_filial
            FROM pessoas p
            LEFT JOIN filiais f ON p.id_filial = f.id
            WHERE p.id_filial = %s
            ORDER BY p.nome ASC
        """, (id_filial,))
        
    clientes = cursor.fetchall()
    cursor.close()
    filiais = AdminModel.get_filiais()
    
    return render_template('clientes.html', clientes=clientes, filiais=filiais)


# === 33. EXCLUSÃO DE CONTA E ANONIMIZAÇÃO (LGPD) ===
@app.route('/perfil/excluir_conta', methods=['POST'])
def excluir_conta_lgpd():
    if not session.get('logged_in'):
        return redirect(url_for('login'))

    user_code = session.get('user_code')
    try:
        cursor = jb_solucoes_db.connection.cursor()
        
        cursor.execute("""
            UPDATE pessoas 
            SET nome = 'Cliente Excluído (LGPD)', 
                endereco = 'Anonimizado', 
                email = 'anonimizado@lgpd.com', 
                telefone = '00000000000', 
                codigo = '00000000000'
            WHERE id = %s
        """, (user_code,))

        cursor.execute("""
            UPDATE usuarios 
            SET ativo = 0, senha = 'lgpd_deleted_account'
            WHERE id_pessoa = %s
        """, (user_code,))

        jb_solucoes_db.connection.commit()
        cursor.close()

        session.clear()
        flash("A sua conta e dados pessoais foram excluídos com sucesso, em conformidade com a LGPD.", "success")
        return redirect(url_for('main_page'))
        
    except Exception as e:
        print("Erro na exclusão LGPD:", e)
        flash("Ocorreu um erro ao processar a exclusão. Contacte o suporte.", "danger")
        return redirect(url_for('perfil_page'))


# === 34. CONTROLE INTERNO DE LOCAÇÕES ===
@app.route("/colaborador/locacoes", methods=["GET", "POST"])
def gerenciar_locacoes():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        flash("Acesso restrito à equipa interna.", "danger")
        return redirect(url_for('login'))

    perfil = session.get('user_perfil')
    id_filial = session.get('id_filial')
    cursor = jb_solucoes_db.connection.cursor()

    if request.method == "POST":
        id_cliente = request.form.get("id_cliente")
        id_ferramenta = request.form.get("id_ferramenta")
        dias = int(request.form.get("dias", 1))
        valor_diaria = float(request.form.get("valor_diaria", 0.0).replace(',', '.'))
        valor_total = dias * valor_diaria
        id_colab = session.get('user_code')

        try:
            cursor.execute("""
                SELECT COUNT(*) FROM unidades_ferramenta 
                WHERE id_ferramenta = %s AND id_filial = %s AND status = 'Disponível'
            """, (id_ferramenta, id_filial))
            estoque_resultado = cursor.fetchone()
            estoque_disponivel = estoque_resultado[0] if estoque_resultado else 0
            
            if estoque_disponivel <= 0:
                flash("Operação bloqueada: Não há unidades disponíveis desta ferramenta no momento na sua filial.", "warning")
                return redirect(url_for('gerenciar_locacoes'))

            cursor.execute("""
                INSERT INTO locacoes (id_pessoa, id_ferramenta, dias, valor_diaria, valor_total, status, id_filial, id_colaborador)
                VALUES (%s, %s, %s, %s, %s, 'Alugado', %s, %s)
            """, (id_cliente, id_ferramenta, dias, valor_diaria, valor_total, id_filial, id_colab))
            
            jb_solucoes_db.connection.commit()
            flash("Locação registada com sucesso no sistema!", "success")
        except Exception as e:
            print("Erro ao registar locação:", e)
            flash("Erro ao salvar a locação na base de dados.", "danger")
        
        return redirect(url_for('gerenciar_locacoes'))

    # Separa clientes por unidade conforme o login
    if perfil in ['admin', 'administrador'] or id_filial is None:
        cursor.execute("SELECT id, nome, codigo FROM pessoas ORDER BY nome ASC")
    else:
        cursor.execute("SELECT id, nome, codigo FROM pessoas WHERE id_filial = %s ORDER BY nome ASC", (id_filial,))
    clientes = cursor.fetchall()
    
    cursor.execute("SELECT id, marca, modelo FROM ferramentas WHERE operacao IN ('Alugar', 'Ambos')")
    ferramentas = cursor.fetchall()

    query_locacoes = """
        SELECT l.id, p.nome, f.marca, f.modelo, l.dias, l.valor_total, DATE_FORMAT(l.data_locacao, '%%d/%%m/%%Y'), l.status
        FROM locacoes l
        JOIN pessoas p ON l.id_pessoa = p.id
        JOIN ferramentas f ON l.id_ferramenta = f.id
        WHERE (l.id_filial = %s OR %s IS NULL)
        ORDER BY l.data_locacao DESC
    """
    cursor.execute(query_locacoes, (id_filial, id_filial))
    locacoes = cursor.fetchall()
    cursor.close()

    return render_template('locacoes.html', clientes=clientes, ferramentas=ferramentas, locacoes=locacoes)


# === 35. EXCLUIR FERRAMENTA DO CATÁLOGO ===
@app.route('/admin/ferramenta/excluir/<int:id>', methods=['POST'])
def excluir_ferramenta(id):
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        flash("Acesso negado.", "danger")
        return redirect(url_for('login'))
    
    try:
        cursor = jb_solucoes_db.connection.cursor()
        cursor.execute("DELETE FROM ferramentas WHERE id = %s", (id,))
        jb_solucoes_db.connection.commit()
        cursor.close()
        
        flash("Ferramenta excluída do catálogo com sucesso!", "success")
        
    except Exception as e:
        print("Erro ao excluir ferramenta:", e)
        flash("Não é possível excluir. Existem unidades no estoque ou registos de locação vinculados a esta ferramenta.", "warning")
        
    return redirect(url_for('gerenciar_ferramentas'))


# === 36. EXCLUIR ORDEM DE SERVIÇO ===
@app.route('/colaborador/orcamentos/excluir/<int:id_servico>', methods=['POST'])
def excluir_os(id_servico):
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))

    try:
        cursor = jb_solucoes_db.connection.cursor()
        
        # 1º Apaga peças vinculadas à manutenção desta OS
        cursor.execute("""
            DELETE FROM manutencao_pecas 
            WHERE id_manutencao IN (SELECT id FROM manutencoes WHERE id_servico = %s)
        """, (id_servico,))
        
        # 2º Apaga os dados da manutenção atrelados a esta OS
        cursor.execute("DELETE FROM manutencoes WHERE id_servico = %s", (id_servico,))
        
        # 3º Apaga a Ordem de Serviço principal
        cursor.execute("DELETE FROM servicos WHERE id = %s", (id_servico,))
        
        jb_solucoes_db.connection.commit()
        cursor.close()
        
        flash("Ordem de Serviço excluída com sucesso!", "success")
    except Exception as e:
        print("Erro ao excluir OS:", e)
        flash("Erro ao excluir a Ordem de Serviço.", "danger")
        
    return redirect(request.referrer or url_for('orcamentos_page'))


# === 37. CADASTRO DE PEÇAS NO PAINEL ADMIN ===
@app.route('/colaborador/pecas/adicionar', methods=['POST'])
def adicionar_peca():
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador', 'colaborador']:
        return redirect(url_for('login'))
        
    codigo_barras = request.form.get('codigo_barras')
    nome = request.form.get('nome')
    fabricante = request.form.get('fabricante')
    custo = request.form.get('custo').replace(',', '.')
    preco_venda = request.form.get('preco_venda').replace(',', '.')
    quantidade = request.form.get('quantidade', 0)
    
    id_filial = session.get('id_filial') or 1
    
    try:
        cursor = jb_solucoes_db.connection.cursor()
        
        cursor.execute("""
            INSERT INTO pecas (codigo_barras, nome, fabricante, custo, preco_venda) 
            VALUES (%s, %s, %s, %s, %s)
        """, (codigo_barras, nome, fabricante, custo, preco_venda))
        
        id_peca = cursor.lastrowid
        
        cursor.execute("""
            INSERT INTO estoque_pecas (quantidade_atual, quantidade_minima, id_peca, id_filial)
            VALUES (%s, %s, %s, %s)
        """, (quantidade, 5, id_peca, id_filial)) 
        
        jb_solucoes_db.connection.commit()
        cursor.close()
        
        flash("Peça cadastrada no estoque com sucesso!", "success")
    except Exception as e:
        print("Erro ao cadastrar peça:", e)
        flash("Erro: Verifique se o Código de Barras já está cadastrado.", "danger")
        
    return redirect(request.referrer or url_for('colaborador_dashboard'))


# === 38. ALTERAR UNIDADE / FILIAL (CLIENTE OU COLABORADOR) ===
@app.route('/admin/alterar_filial/<int:id_pessoa>', methods=['POST'])
def alterar_filial_pessoa(id_pessoa):
    if not session.get('logged_in') or session.get('user_perfil') not in ['admin', 'administrador']:
        flash("Acesso negado. Apenas administradores podem alterar a unidade.", "danger")
        return redirect(request.referrer or url_for('main_page'))

    nova_filial = request.form.get('id_filial')
    nova_filial = int(nova_filial) if nova_filial else None

    try:
        cursor = jb_solucoes_db.connection.cursor()
        cursor.execute("UPDATE pessoas SET id_filial = %s WHERE id = %s", (nova_filial, id_pessoa))
        jb_solucoes_db.connection.commit()
        cursor.close()
        flash("Unidade atualizada com sucesso!", "success")
    except Exception as e:
        print("Erro ao alterar unidade:", e)
        flash("Erro ao atualizar a unidade.", "danger")

    return redirect(request.referrer or url_for('gerenciar_clientes'))


if __name__ == "__main__":
    app.run(debug=not IS_PROD)