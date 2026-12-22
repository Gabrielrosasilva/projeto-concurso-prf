// O campo que grava sozinho (PRF-122): a anotacao do dia e o texto do "como
// foi" de cada faixa, na tela Hoje.
//
// O textarea com `data-grava-em` (o endereco) e `data-aviso` (o id do "salvo
// às") grava 1,2 s depois de eu parar de digitar, ao sair do campo e ao fechar
// a pagina. Os campos ocultos do formulario dele (data, bloco, indice, titulo)
// vao junto. Sem este arquivo, o texto grava pelo botao (o "Salvar a nota" da
// faixa, o "Salvar a meta" do dia) - a tela funciona sem JavaScript, como com
// os outros dois (docs/decisoes.md).
(function () {
  var CAMPOS = ['data', 'bloco', 'indice', 'titulo'];
  document.querySelectorAll('textarea[data-grava-em]').forEach(function (campo) {
    var aviso = document.getElementById(campo.dataset.aviso);
    var gravado = campo.value;
    var espera = null;
    function dizer(texto, classe) {
      if (!aviso) return;
      aviso.textContent = texto;
      aviso.className = 'ds-salvo' + (classe ? ' ds-salvo--' + classe : '');
    }
    function corpo() {
      var dados = new FormData();
      CAMPOS.forEach(function (nome) {
        var oculto = campo.form && campo.form.elements[nome];
        if (oculto) dados.append(nome, oculto.value);
      });
      dados.append(campo.name, campo.value);
      return dados;
    }
    function gravar(fechando) {
      clearTimeout(espera);
      espera = null;
      if (campo.value === gravado) return;
      var enviado = campo.value;
      if (fechando && navigator.sendBeacon) {
        // A pagina esta indo embora: o beacon chega mesmo sem resposta.
        if (navigator.sendBeacon(campo.dataset.gravaEm, corpo())) gravado = enviado;
        return;
      }
      dizer('salvando…');
      fetch(campo.dataset.gravaEm, {method: 'POST', body: corpo(), keepalive: true})
        .then(function (r) { return r.json().then(function (j) { return [r.ok, j]; }); })
        .then(function (par) {
          if (par[0] && par[1].ok) {
            gravado = enviado;
            dizer(campo.value === enviado ? '✓ salvo às ' + par[1].salvo_as : 'escrevendo…', 'ok');
          } else {
            dizer('⚠ não salvou: ' + (par[1].erro || 'recusado'), 'erro');
          }
        })
        .catch(function () { dizer('⚠ não salvou: o radar está rodando?', 'erro'); });
    }
    campo.addEventListener('input', function () {
      dizer('escrevendo…');
      clearTimeout(espera);
      espera = setTimeout(gravar, 1200);
    });
    campo.addEventListener('blur', function () { gravar(false); });
    window.addEventListener('pagehide', function () { gravar(true); });
  });
})();
